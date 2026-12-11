"""Scoped recall and summary requests to explicitly registered memory plugins."""

from collections.abc import Mapping
import json
import logging

from companion_v2.adapters.astrbot.memory_providers import (
    PROVIDER_API_VERSION, memory_context_document, memory_provider_registry,
)
from companion_v2.capabilities.memory_push import (
    build_daily_outfit_push_record,
    build_generated_photo_push_record,
    build_qzone_life_post_push_record,
    push_memory,
)
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind


logger = logging.getLogger(__name__)
SOURCE_PLUGIN = "astrbot_plugin_private_companion"


def memory_read_request(context, *, purpose, query="", limit=8, max_chars=2400, turn_intent_bundle=None):
    if (context.scope.kind is not ScopeKind.PRIVATE
            or context.audience.recipients != (context.actor.subject,)):
        raise TaskError("memory_private_context_required", "external recall requires the original private audience")
    # Use the same serialized identities as the core; native user, bot, account,
    # persona and window identifiers must never be inferred from a query string.
    payload = {"schema": PROVIDER_API_VERSION, "source_plugin": SOURCE_PLUGIN,
               "purpose": purpose, "query": query, "limit": limit, "max_chars": max_chars,
               "context": memory_context_document(context)}
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_laya_bundle:
        payload["laya_turn_bundle"] = bundle.memory_bridge_payload()
    return payload


def authorize_memory_request(application, context, registry, entry, request):
    from companion_v2.relationships.account_links import PrivateAccountLinks
    if not entry.linked_memory_read:
        group = PrivateAccountLinks(application.runtime).group_for(context)
        if group and group.get("memory", {}).get("enabled") is True:
            raise TaskError("linked_memory_provider_upgrade_required", "memory provider must support revocable linked reads")
        # Do not put opaque Python objects into an older provider's JSON API.
        return request
    from companion_v2.relationships.account_link_memory import read_scope
    return registry.issue_memory_read(entry, request,
        lambda: read_scope(application, context, request["purpose"]))


def validate_memory_request(registry, request):
    if "_memory_read_lease" in request:
        registry.authorize_memory_read(request)


async def _read_external_memory(native_context, application, context, *, query="", purpose="recall",
                                respect_model_memory_owner=True, limit=None, max_chars=None,
                                turn_intent_bundle=None):
    registry = memory_provider_registry(native_context)
    if registry is None or context.scope.kind is not ScopeKind.PRIVATE:
        return None
    if respect_model_memory_owner:
        # When an active external memory plugin declares handles_model_memory=True
        # (e.g. Memory Companion injecting via its own on_llm_request hook),
        # foreground core replies defer completely to avoid duplicate recall
        # and duplicate context injection.
        if registry.select(handles_model_memory=True) is not None:
            return None
        entry = registry.select("read", handles_model_memory=False)
    else:
        entry = registry.select("read")
    if entry is None:
        return None
    try:
        access = application.memory.writer.access
        access.check(context)
        policy = access.policy_for(context)
        if respect_model_memory_owner and (
                not policy.automatic_context or not policy.context_items or not policy.context_chars):
            return None
        effective_limit = policy.context_items if limit is None else int(limit)
        effective_chars = policy.context_chars if max_chars is None else int(max_chars)
        if effective_limit <= 0 or effective_chars <= 0:
            return None
        raw_query = str(query or "")
        if policy.query_chars <= 0:
            bounded_query = ""
        elif respect_model_memory_owner:
            bounded_query = raw_query[-policy.query_chars:]
        else:
            bounded_query = raw_query[:policy.query_chars]
        request = memory_read_request(context, purpose=purpose,
            query=bounded_query,
            limit=effective_limit, max_chars=effective_chars, turn_intent_bundle=turn_intent_bundle)
        request = authorize_memory_request(application, context, registry, entry, request)
        result = await registry.invoke(entry, "read", request)
        validate_memory_request(registry, request)
        access.check(context)
        policy = access.policy_for(context)
        if respect_model_memory_owner and not policy.automatic_context:
            return None
        if not isinstance(result, Mapping) or not isinstance(result.get("items"), (list, tuple)):
            raise ValueError("memory reader must return an items list")
        items, remaining = [], effective_chars
        for value in result["items"][:effective_limit]:
            if not isinstance(value, Mapping) or not isinstance(value.get("content"), str):
                continue
            item = {key: value[key] for key in ("id", "content", "occurred_at", "source",
                    "source_session_id", "source_user_id", "source_bot_id", "source_original_bot_id")
                    if isinstance(value.get(key), str)}
            if not item["content"].strip():
                continue
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size > remaining:
                continue
            items.append(item)
            remaining -= size
        if not items:
            return None
        return {"provider_id": entry.provider_id, "items": items, "_context_key": context.key,
                "_registry": registry, "_registration": entry, "_request": request}
    except Exception as error:
        logger.warning("[CompanionV2] 外部记忆召回未注入 error_type=%s", type(error).__name__)
        return None


async def prepare_external_memory(native_context, application, context, native_input, *, turn_intent_bundle=None):
    """Foreground core-reply external memory recall (defers to handles_model_memory=True)."""
    return await _read_external_memory(
        native_context, application, context,
        query=str(getattr(native_input, "text", "") or ""),
        purpose="recall",
        respect_model_memory_owner=True,
        turn_intent_bundle=turn_intent_bundle,
    )


async def _read_memory_owner_fallback(native_context, application, context, *, query="", purpose="recall",
                                      limit=8, max_chars=2400):
    """Fallback to active ``read_memory_owner`` bridge when no registry ``read`` provider is registered."""
    if native_context is None or context.scope.kind is not ScopeKind.PRIVATE:
        return None
    try:
        from companion_v2.adapters.astrbot.memory_owner import read_memory_owner
        owner_handle = read_memory_owner(native_context)
    except Exception:
        return None
    if not owner_handle.ownership.delegated or owner_handle.handle is None:
        return None
    handle = owner_handle.handle
    reader = None
    for method_name in ("recall_for_private_companion", "read_memories", "recall_memories", "query_memories"):
        candidate = getattr(handle, method_name, None)
        if callable(candidate):
            reader = candidate
            break
    if reader is None:
        return None
    try:
        access = application.memory.writer.access
        access.check(context)
        policy = access.policy_for(context)
        effective_limit = policy.context_items if limit is None else int(limit)
        effective_chars = policy.context_chars if max_chars is None else int(max_chars)
        if effective_limit <= 0 or effective_chars <= 0:
            return None
        bounded_query = str(query or "")[:policy.query_chars] if policy.query_chars > 0 else ""
        request = memory_read_request(
            context, purpose=purpose, query=bounded_query,
            limit=effective_limit, max_chars=effective_chars,
        )
        raw = reader(request)
        if hasattr(raw, "__await__"):
            raw = await raw
        if not isinstance(raw, Mapping) or not isinstance(raw.get("items"), (list, tuple)):
            return None
        items, remaining = [], effective_chars
        for value in raw["items"][:effective_limit]:
            if not isinstance(value, Mapping) or not isinstance(value.get("content"), str):
                continue
            item = {key: value[key] for key in ("id", "content", "occurred_at", "source",
                    "source_session_id", "source_user_id", "source_bot_id", "source_original_bot_id")
                    if isinstance(value.get(key), str)}
            if not item["content"].strip():
                continue
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size > remaining:
                continue
            items.append(item)
            remaining -= size
        if not items:
            return None
        provider_id = str(owner_handle.ownership.plugin_id or "memory_companion")
        return {"provider_id": provider_id, "items": items}
    except Exception as error:
        logger.warning("[CompanionV2] 外部记忆桥回退召回未注入 error_type=%s", type(error).__name__)
        return None


async def prepare_background_external_memory(native_context, application, context, *,
                                             query="", purpose="recall", limit=8, max_chars=2400):
    """Background task (proactive/diary/reflect) read bridge, kept intact even when handles_model_memory=True."""
    material = await _read_external_memory(
        native_context, application, context,
        query=query,
        purpose=purpose,
        respect_model_memory_owner=False,
        limit=limit,
        max_chars=max_chars,
    )
    if material is not None:
        return material
    return await _read_memory_owner_fallback(
        native_context, application, context,
        query=query, purpose=purpose, limit=limit, max_chars=max_chars,
    )


def background_external_memory_reader(native_context, application):
    """Narrow async read port for background tasks (e.g. proactive compose/judge).

    Keeps ``companion_v2`` decoupled from ``astrbot_host`` while delegating
    authorization, lease checks, active-provider checks, and fail-open bounds
    to :func:`prepare_background_external_memory`.
    """

    async def _read(context, *, query="", purpose="recall", limit=8, max_chars=2400):
        material = await prepare_background_external_memory(
            native_context,
            application,
            context,
            query=query,
            purpose=purpose,
            limit=limit,
            max_chars=max_chars,
        )
        if not material or not material.get("items"):
            return None
        return {"provider_id": material["provider_id"], "items": material["items"]}

    return _read


def external_memory_section(material, application, context):
    from .core_reply_context import MEMORY_INSTRUCTION

    if (not material or context.scope.kind is not ScopeKind.PRIVATE
            or material["_context_key"] != context.key):
        return ""
    registry, entry = material["_registry"], material["_registration"]
    if not registry.active(entry) or registry.select(handles_model_memory=True) is not None:
        return ""
    try:
        validate_memory_request(registry, material.get("_request", {}))
    except Exception:
        return ""
    application.memory.writer.access.check(context)
    if not application.memory.writer.access.policy_for(context).automatic_context:
        return ""
    payload = json.dumps({"provider_id": material["provider_id"], "items": material["items"]},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "\n\n【外部记忆参考】\n" + MEMORY_INSTRUCTION + "\n" + payload


# --- Expanded living-stream push helpers (fail-open no-op when absent) ------

def resolve_memory_push_port(application_or_port):
    """Extract a ``MemoryPushPort`` from either an application object or direct port."""
    if application_or_port is None:
        return None
    if callable(getattr(application_or_port, "push", None)):
        return application_or_port
    for attr in ("memory_push",):
        candidate = getattr(application_or_port, attr, None)
        if callable(getattr(candidate, "push", None)):
            return candidate
    for child in ("journal_writer", "proactive"):
        nested = getattr(application_or_port, child, None)
        candidate = getattr(nested, "memory_push", None) if nested is not None else None
        if callable(getattr(candidate, "push", None)):
            return candidate
    return None


async def push_daily_outfit_memory(
    port_or_app,
    context,
    *,
    local_date: str,
    outfit_summary: str,
    image_id: str = "",
    weather: str = "",
    occurred_at: str = "",
) -> str | None:
    """Push a confirmed daily outfit summary into the external memory stream."""
    port = resolve_memory_push_port(port_or_app)
    if port is None:
        return None
    record = build_daily_outfit_push_record(
        context,
        local_date=local_date,
        outfit_summary=outfit_summary,
        image_id=image_id,
        weather=weather,
        occurred_at=occurred_at,
    )
    if record is None:
        return None
    return await push_memory(port, record)


async def push_generated_photo_memory(
    port_or_app,
    context,
    *,
    artifact_id: str,
    caption: str,
    prompt: str = "",
    occurred_at: str = "",
) -> str | None:
    """Push a delivered generated photo caption into the external memory stream."""
    port = resolve_memory_push_port(port_or_app)
    if port is None:
        return None
    record = build_generated_photo_push_record(
        context,
        artifact_id=artifact_id,
        caption=caption,
        prompt=prompt,
        occurred_at=occurred_at,
    )
    if record is None:
        return None
    return await push_memory(port, record)


async def push_qzone_life_post_memory(
    port_or_app,
    context,
    *,
    operation_id: str,
    text: str,
    image_count: int = 0,
    occurred_at: str = "",
) -> str | None:
    """Push a published QZone life post into the external memory stream."""
    port = resolve_memory_push_port(port_or_app)
    if port is None:
        return None
    record = build_qzone_life_post_push_record(
        context,
        operation_id=operation_id,
        text=text,
        image_count=image_count,
        occurred_at=occurred_at,
    )
    if record is None:
        return None
    return await push_memory(port, record)


# --- Linked-account default-persona & pull-based memory scope helpers -------

def resolve_default_persona_id(native_context, member) -> str | None:
    """Resolve AstrBot's explicitly configured default persona ID for a ``[%None]`` binding.

    Returns ``None`` when no explicit default persona is configured so unconfigured
    or ambiguous hosts never fabricate a synthetic persona consent.
    """
    if native_context is None or not isinstance(member, Mapping):
        return None
    manager = getattr(native_context, "persona_manager", None)
    if manager is not None:
        record = getattr(manager, "selected_default_persona_v3", None)
        if isinstance(record, Mapping):
            pid = str(record.get("name") or record.get("persona_id") or "").strip()
            if pid and pid != "[%None]":
                return pid
        elif record is not None:
            pid = str(getattr(record, "name", "") or getattr(record, "persona_id", "") or "").strip()
            if pid and pid != "[%None]":
                return pid
        default_name = getattr(manager, "default_persona", None)
        if isinstance(default_name, str):
            default_name = default_name.strip()
            if default_name and default_name != "[%None]":
                return default_name
    getter = getattr(native_context, "get_config", None)
    if callable(getter):
        platform = str(member.get("platform") or "").strip()
        native_account = str(member.get("native_account_id") or "").strip()
        umo = f"{platform}:FriendMessage:{native_account}" if platform and native_account else None
        try:
            cfg = getter(umo=umo)
        except Exception:
            cfg = None
        if isinstance(cfg, Mapping):
            agent = cfg.get("agent")
            if isinstance(agent, Mapping) and agent:
                agent_cfg = agent.get("config")
                if isinstance(agent_cfg, Mapping):
                    if agent.get("runtime") == "astrbot":
                        persona = agent_cfg.get("persona")
                        selected = persona.get("persona_id") if isinstance(persona, Mapping) else None
                    else:
                        selected = agent_cfg.get("persona_id")
                    if isinstance(selected, str) and selected.strip() and selected.strip() != "[%None]":
                        return selected.strip()
            runner = cfg.get("agent_runner")
            if isinstance(runner, Mapping) and runner:
                runner_cfg = runner.get("config")
                if isinstance(runner_cfg, Mapping):
                    if runner.get("runner_type") == "local":
                        persona = runner_cfg.get("persona")
                        selected = persona.get("persona_id") if isinstance(persona, Mapping) else None
                    else:
                        selected = runner_cfg.get("persona_id")
                    if isinstance(selected, str) and selected.strip() and selected.strip() != "[%None]":
                        return selected.strip()
            provider_settings = cfg.get("provider_settings")
            if isinstance(provider_settings, Mapping):
                selected = provider_settings.get("default_personality")
                if isinstance(selected, str) and selected.strip() and selected.strip() != "[%None]":
                    return selected.strip()
    return None


def resolve_linked_memory_scope_checked(
    application,
    session_id: str,
    *,
    purpose: str = "recall",
) -> tuple[dict | None, str]:
    """Resolve the live revocable linked memory scope for one private AstrBot UMO with denial reason.

    Returns ``(scope_dict, "")`` ONLY when ``session_id`` maps to an authenticated
    private route whose currently active role/persona belongs to a linked group with
    ``memory.enabled == True``. Otherwise returns ``(None, reason_code)``.
    """
    if application is None or not isinstance(session_id, str):
        return None, "invalid_request"
    if purpose not in ("recall", "summary"):
        return None, "invalid_request"
    sid = session_id.strip()
    if ":FriendMessage:" not in sid:
        return None, "non_private_session"
    platform, native_scope_id = sid.split(":FriendMessage:", 1)
    platform = platform.strip()
    native_scope_id = native_scope_id.strip()
    if not platform or not native_scope_id:
        return None, "invalid_request"
    runtime = getattr(application, "runtime", None)
    resolve = getattr(application, "private_account_link_resolve", None)
    if runtime is None or not callable(resolve):
        return None, "host_unavailable"
    try:
        from companion_v2.relationships.account_links import PrivateAccountLinks
        from companion_v2.relationships.account_link_context import DEFAULT_PERSONA_PREFIX
        from companion_v2.relationships.account_link_memory import read_scope

        state = PrivateAccountLinks(runtime).read()
    except Exception:
        return None, "host_unavailable"
    groups = state.get("groups") if isinstance(state, Mapping) else None
    if not isinstance(groups, list) or not groups:
        return None, "link_revoked"

    candidates = []
    for group in groups:
        if not isinstance(group, Mapping):
            continue
        memory_cfg = group.get("memory")
        if not isinstance(memory_cfg, Mapping) or memory_cfg.get("enabled") is not True:
            continue
        for member in group.get("members") or ():
            if (
                isinstance(member, Mapping)
                and member.get("platform") == platform
                and member.get("native_account_id") == native_scope_id
            ):
                candidates.append((group, dict(member)))
                break
    if not candidates:
        return None, "link_revoked"

    active_binding_fn = getattr(application, "private_account_link_active_binding", None)
    filtered = []
    saw_persona_mismatch = False
    for group, member in candidates:
        active_binding = None
        if callable(active_binding_fn):
            try:
                active_binding = active_binding_fn(member)
            except Exception:
                active_binding = None
            if isinstance(active_binding, Mapping) and active_binding.get("role_id"):
                if str(active_binding.get("role_id")) != str(member.get("role_id") or ""):
                    saw_persona_mismatch = True
                    continue
        filtered.append((group, member, active_binding))

    if not filtered:
        return None, "persona_switched" if saw_persona_mismatch else "link_revoked"
    if len(filtered) > 1:
        return None, "scope_ambiguous"

    _matched_group, matched_member, active_binding = filtered[0]
    try:
        context = resolve(matched_member)
    except TaskError as error:
        code = str(getattr(error, "code", "") or "")
        if code in ("account_link_route_changed", "role_binding_changed"):
            return None, "persona_switched"
        return None, code or "scope_unavailable"
    except Exception:
        return None, "scope_unavailable"

    if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None, "non_private_session"

    role_binding = getattr(context, "role_binding", None)
    role_obj = getattr(role_binding, "role", None)
    role_id = str(getattr(role_obj, "subject_id", "") or matched_member.get("role_id") or "")
    role_binding_revision = getattr(role_binding, "revision", None)
    if isinstance(active_binding, Mapping) and active_binding.get("role_id"):
        if role_id != str(active_binding.get("role_id")):
            return None, "persona_switched"
        active_rev = active_binding.get("role_binding_revision")
        if type(active_rev) is int and type(role_binding_revision) is int and role_binding_revision != active_rev:
            return None, "persona_switched"

    try:
        scope = read_scope(application, context, purpose)
    except TaskError as error:
        code = str(getattr(error, "code", "") or "")
        if code == "account_link_memory_scope_changed":
            return None, "persona_switched"
        return None, code or "access_denied"
    except Exception:
        return None, "scope_unavailable"

    if not isinstance(scope, dict) or not scope.get("group_id"):
        return None, "link_revoked"

    result = dict(scope)
    result.setdefault("acl_revision", result.get("revision", 0))
    if role_id:
        result["role_id"] = role_id
    if type(role_binding_revision) is int:
        result["role_binding_revision"] = role_binding_revision
    persona_id = str(result.get("persona_id") or "")
    if persona_id.startswith(DEFAULT_PERSONA_PREFIX):
        default_persona_fn = getattr(application, "private_account_link_default_persona", None)
        if callable(default_persona_fn):
            try:
                resolved_default = default_persona_fn(matched_member)
                if isinstance(resolved_default, str) and resolved_default.strip():
                    result["default_persona_id"] = resolved_default.strip()
            except Exception:
                pass
    return result, ""


def resolve_linked_memory_scope_for_application(application, session_id: str, *, purpose: str = "recall"):
    """Resolve the live revocable linked memory scope for one private AstrBot UMO.

    Returns a pure JSON-serializable dict ONLY when ``session_id`` maps to an
    authenticated private route inside a linked group with ``memory.enabled == True``.
    Otherwise returns ``None`` (unlinked, group chat, disabled, revoked, or unavailable).
    """
    scope, _reason = resolve_linked_memory_scope_checked(application, session_id, purpose=purpose)
    return scope


def resolve_linked_memory_scope_for_session_checked(
    controller,
    session_id: str,
    *,
    purpose: str = "recall",
) -> tuple[dict | None, str]:
    """Resolve a live revocable linked memory scope with denial reason from an active host controller."""
    if controller is None or getattr(controller, "_terminated", False):
        return None, "host_stopped"
    session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
    application = getattr(session, "application", None) if session is not None else None
    if application is None:
        return None, "host_unavailable"
    return resolve_linked_memory_scope_checked(application, session_id, purpose=purpose)


def resolve_linked_memory_scope_for_session(controller, session_id: str, *, purpose: str = "recall"):
    """Resolve a live revocable linked memory scope from an active host controller."""
    scope, _reason = resolve_linked_memory_scope_for_session_checked(controller, session_id, purpose=purpose)
    return scope
