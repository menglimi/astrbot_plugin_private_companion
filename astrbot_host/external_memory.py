"""Scoped recall and summary requests to explicitly registered memory plugins."""

import asyncio
from collections.abc import Mapping
import inspect
import json
import logging

from companion_v2.adapters.astrbot.memory_identity import (
    CanonicalMemoryIdentity,
    resolve_astrbot_memory_identity,
)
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


def _resolve_read_identity(native_context, application, context) -> CanonicalMemoryIdentity:
    effective_native = native_context or getattr(application, "host_context", None)
    resolved = None
    bridge = None
    memory_push = getattr(application, "memory_push", None)
    resolver = getattr(memory_push, "_identity_resolver", None)
    owner = getattr(resolver, "__self__", None) if callable(resolver) else None
    if owner is not None:
        bridge = getattr(owner, "bridge", None)
        canonical_getter = getattr(owner, "_canonical_memory_identity", None)
        if callable(canonical_getter):
            try:
                candidate = canonical_getter(context, native_context=effective_native)
                if isinstance(candidate, CanonicalMemoryIdentity):
                    return candidate
                if isinstance(candidate, Mapping):
                    resolved = candidate
            except Exception:
                resolved = None
    elif callable(resolver) and getattr(resolver, "__name__", "") != "_memory_push_identity":
        try:
            candidate = resolver(context)
            if isinstance(candidate, (Mapping, CanonicalMemoryIdentity)):
                resolved = candidate
        except Exception:
            resolved = None
    return resolve_astrbot_memory_identity(
        context,
        native_context=effective_native,
        bridge=bridge,
        runtime=getattr(application, "runtime", None),
        resolved=resolved,
    )


def memory_read_request(
    context,
    *,
    purpose,
    query="",
    limit=8,
    max_chars=2400,
    turn_intent_bundle=None,
    native_context=None,
    identity=None,
    bridge=None,
    runtime=None,
):
    if (context.scope.kind is not ScopeKind.PRIVATE
            or context.audience.recipients != (context.actor.subject,)):
        raise TaskError("memory_private_context_required", "external recall requires the original private audience")
    # Use the same serialized identities as the core; native user, bot, account,
    # persona and window identifiers must never be inferred from a query string.
    canonical = (
        identity
        if isinstance(identity, CanonicalMemoryIdentity)
        else resolve_astrbot_memory_identity(
            context,
            native_context=native_context,
            bridge=bridge,
            runtime=runtime,
            resolved=identity if isinstance(identity, Mapping) else None,
        )
    )
    payload = {"schema": PROVIDER_API_VERSION, "source_plugin": SOURCE_PLUGIN,
               "purpose": purpose, "query": query, "limit": limit, "max_chars": max_chars,
               "context": memory_context_document(context)}
    identity_block = canonical.read_identity_block()
    if identity_block:
        payload["identity"] = identity_block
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


_EXTERNAL_CORE_ITEM_KEYS = (
    "id", "content", "occurred_at", "source",
    "source_session_id", "source_user_id", "source_bot_id", "source_original_bot_id",
)
_EXTERNAL_PROSPECTIVE_SCALAR_KEYS = (
    "id", "memory_id", "loop_id", "kind", "cue_kind", "owner", "topic", "content", "title",
    "surface_phrase", "true_meaning", "due_at", "trigger_hint", "recurrence",
    "origin_vibe", "admission", "valid_from", "valid_to", "expires_at",
    "supersedes_id", "status", "occurred_at", "note", "natural_moment", "phrase", "meaning",
)
_PROSPECTIVE_ITEM_KINDS = frozenset({"open_loop", "promise", "commitment", "playful_seed", "ritual"})


def _sanitize_prospective_entry(value):
    if not isinstance(value, Mapping):
        return None
    entry = {}
    for key in _EXTERNAL_PROSPECTIVE_SCALAR_KEYS:
        raw = value.get(key)
        if isinstance(raw, str) and raw.strip():
            entry[key] = raw.strip()[:240]
    if isinstance(value.get("soft_miss_count"), int) and not isinstance(value.get("soft_miss_count"), bool):
        entry["soft_miss_count"] = max(0, min(100, value["soft_miss_count"]))
    if isinstance(value.get("playful_seed"), bool):
        entry["playful_seed"] = value["playful_seed"]
    if isinstance(value.get("is_open_loop"), bool):
        entry["is_open_loop"] = value["is_open_loop"]
    for meta_key in ("meta", "metadata"):
        raw_meta = value.get(meta_key)
        if isinstance(raw_meta, Mapping):
            clean_meta = {}
            for k in _EXTERNAL_PROSPECTIVE_SCALAR_KEYS:
                rv = raw_meta.get(k)
                if isinstance(rv, str) and rv.strip():
                    clean_meta[k] = rv.strip()[:240]
            if isinstance(raw_meta.get("soft_miss_count"), int) and not isinstance(raw_meta.get("soft_miss_count"), bool):
                clean_meta["soft_miss_count"] = max(0, min(100, raw_meta["soft_miss_count"]))
            if isinstance(raw_meta.get("playful_seed"), bool):
                clean_meta["playful_seed"] = raw_meta["playful_seed"]
            if isinstance(raw_meta.get("is_open_loop"), bool):
                clean_meta["is_open_loop"] = raw_meta["is_open_loop"]
            if clean_meta:
                entry[meta_key] = clean_meta
    return entry or None


def _extract_external_prospective_fields(raw_result):
    extras = {}
    if not isinstance(raw_result, Mapping):
        return extras
    for top_key, cap in (("open_loops", 8), ("shared_idioms", 8), ("relational_glossary", 8)):
        raw_list = raw_result.get(top_key)
        if not isinstance(raw_list, (list, tuple)):
            continue
        cleaned = []
        for entry in raw_list[:cap]:
            sanitized = _sanitize_prospective_entry(entry)
            if sanitized is not None:
                cleaned.append(sanitized)
        # Empty lists distinguish a participating provider with no entries from
        # one that did not return this optional field.
        extras[top_key] = cleaned
    # Also promote prospective items embedded inside raw_result["items"] (e.g. meta.is_open_loop=True
    # or explicit surface_phrase+true_meaning) into prospective extras so foreground ``items`` stays
    # strictly limited to documented core fields without losing prospective metadata.
    raw_items = raw_result.get("items")
    if isinstance(raw_items, (list, tuple)):
        seen_loop_ids = {
            str(e.get("id") or e.get("memory_id") or e.get("loop_id") or "")
            for e in extras.get("open_loops", ())
            if isinstance(e, Mapping)
        } - {""}
        seen_idiom_pairs = {
            (str(e.get("surface_phrase") or ""), str(e.get("true_meaning") or ""))
            for e in extras.get("shared_idioms", ())
            if isinstance(e, Mapping)
        } - {("", "")}
        for raw_item in raw_items[:16]:
            if not isinstance(raw_item, Mapping):
                continue
            raw_meta = raw_item.get("meta") if isinstance(raw_item.get("meta"), Mapping) else (
                raw_item.get("metadata") if isinstance(raw_item.get("metadata"), Mapping) else {}
            )
            kind = str(raw_item.get("kind") or raw_meta.get("kind") or "").strip().lower()
            is_loop = (
                kind in _PROSPECTIVE_ITEM_KINDS
                or raw_item.get("is_open_loop") is True
                or raw_meta.get("is_open_loop") is True
                or raw_item.get("playful_seed") is True
                or raw_meta.get("playful_seed") is True
            )
            def _nonempty_str(mapping, *keys):
                for key in keys:
                    val = mapping.get(key)
                    if isinstance(val, str) and val.strip():
                        return val.strip()
                return ""

            has_idiom = bool(
                (_nonempty_str(raw_item, "surface_phrase", "phrase")
                 and _nonempty_str(raw_item, "true_meaning", "meaning"))
                or (_nonempty_str(raw_meta, "surface_phrase", "phrase")
                    and _nonempty_str(raw_meta, "true_meaning", "meaning"))
            )
            if not is_loop and not has_idiom:
                continue
            sanitized = _sanitize_prospective_entry(raw_item)
            if sanitized is None:
                continue
            if is_loop and len(extras.get("open_loops", ())) < 8:
                item_id = str(sanitized.get("id") or sanitized.get("memory_id") or sanitized.get("loop_id") or "")
                if not item_id or item_id not in seen_loop_ids:
                    extras.setdefault("open_loops", []).append(sanitized)
                    if item_id:
                        seen_loop_ids.add(item_id)
            if has_idiom and len(extras.get("shared_idioms", ())) < 8:
                clean_meta = sanitized.get("meta") if isinstance(sanitized.get("meta"), Mapping) else (
                    sanitized.get("metadata") if isinstance(sanitized.get("metadata"), Mapping) else {}
                )
                pair = (
                    _nonempty_str(sanitized, "surface_phrase", "phrase")
                    or _nonempty_str(clean_meta, "surface_phrase", "phrase"),
                    _nonempty_str(sanitized, "true_meaning", "meaning")
                    or _nonempty_str(clean_meta, "true_meaning", "meaning"),
                )
                if pair[0] and pair[1] and pair not in seen_idiom_pairs:
                    idiom_entry = dict(sanitized)
                    idiom_entry.setdefault("surface_phrase", pair[0][:240])
                    idiom_entry.setdefault("true_meaning", pair[1][:240])
                    extras.setdefault("shared_idioms", []).append(idiom_entry)
                    seen_idiom_pairs.add(pair)
    return extras


def _sanitize_external_item(value):
    """Sanitize a single external memory item strictly to documented foreground core fields."""
    if not isinstance(value, Mapping) or not isinstance(value.get("content"), str):
        return None
    item = {key: value[key] for key in _EXTERNAL_CORE_ITEM_KEYS if isinstance(value.get(key), str)}
    if not item.get("content", "").strip():
        return None
    return item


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
        def _prepare_read():
            access = application.memory.writer.access
            access.check(context)
            policy = access.policy_for(context)
            if respect_model_memory_owner and (
                    not policy.automatic_context or not policy.context_items or not policy.context_chars):
                return None
            eff_limit = policy.context_items if limit is None else int(limit)
            eff_chars = policy.context_chars if max_chars is None else int(max_chars)
            if eff_limit <= 0 or eff_chars <= 0:
                return None
            raw_query = str(query or "")
            if policy.query_chars <= 0:
                bounded_query = ""
            elif respect_model_memory_owner:
                bounded_query = raw_query[-policy.query_chars:]
            else:
                bounded_query = raw_query[:policy.query_chars]
            read_identity = _resolve_read_identity(native_context, application, context)
            req = memory_read_request(
                context,
                purpose=purpose,
                query=bounded_query,
                limit=eff_limit,
                max_chars=eff_chars,
                turn_intent_bundle=turn_intent_bundle,
                identity=read_identity,
            )
            req = authorize_memory_request(application, context, registry, entry, req)
            return req, eff_limit, eff_chars

        prepared = await asyncio.to_thread(_prepare_read)
        if prepared is None:
            return None
        request, effective_limit, effective_chars = prepared
        result = await registry.invoke(entry, "read", request)

        def _post_validate() -> bool:
            validate_memory_request(registry, request)
            access = application.memory.writer.access
            access.check(context)
            policy = access.policy_for(context)
            return not (respect_model_memory_owner and not policy.automatic_context)

        if not await asyncio.to_thread(_post_validate):
            return None
        if not isinstance(result, Mapping) or not isinstance(result.get("items"), (list, tuple)):
            raise ValueError("memory reader must return an items list")
        items, remaining = [], effective_chars
        for value in result["items"][:effective_limit]:
            item = _sanitize_external_item(value)
            if item is None:
                continue
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size > remaining:
                continue
            items.append(item)
            remaining -= size
        prospective_extras = {} if respect_model_memory_owner else _extract_external_prospective_fields(result)
        if respect_model_memory_owner and not items:
            return None
        display_label = str(getattr(entry, "display_name", "") or "").strip()
        return {"provider_id": entry.provider_id,
                **({"provider_label": display_label} if display_label and display_label != entry.provider_id else {}),
                "items": items, **prospective_extras,
                "_context_key": context.key, "_registry": registry, "_registration": entry, "_request": request}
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
        def _prepare_fallback():
            access = application.memory.writer.access
            access.check(context)
            policy = access.policy_for(context)
            eff_limit = policy.context_items if limit is None else int(limit)
            eff_chars = policy.context_chars if max_chars is None else int(max_chars)
            if eff_limit <= 0 or eff_chars <= 0:
                return None
            bounded_query = str(query or "")[:policy.query_chars] if policy.query_chars > 0 else ""
            read_identity = _resolve_read_identity(native_context, application, context)
            req = memory_read_request(
                context, purpose=purpose, query=bounded_query,
                limit=eff_limit, max_chars=eff_chars,
                identity=read_identity,
            )
            return req, eff_limit, eff_chars

        prepared = await asyncio.to_thread(_prepare_fallback)
        if prepared is None:
            return None
        request, effective_limit, effective_chars = prepared
        if inspect.iscoroutinefunction(reader):
            raw = await asyncio.wait_for(reader(request), timeout=8.0)
        else:
            raw = await asyncio.wait_for(asyncio.to_thread(reader, request), timeout=8.0)
            if hasattr(raw, "__await__"):
                raw = await asyncio.wait_for(raw, timeout=8.0)
        application.memory.writer.access.check(context)
        if not isinstance(raw, Mapping) or not isinstance(raw.get("items"), (list, tuple)):
            return None
        items, remaining = [], effective_chars
        for value in raw["items"][:effective_limit]:
            item = _sanitize_external_item(value)
            if item is None:
                continue
            size = len(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
            if size > remaining:
                continue
            items.append(item)
            remaining -= size
        prospective_extras = _extract_external_prospective_fields(raw)
        provider_id = str(
            getattr(owner_handle.ownership, "provider", None)
            or getattr(owner_handle.ownership, "plugin_id", None)
            or "memory_companion"
        )
        label = str(getattr(owner_handle.ownership, "display_name", "") or "").strip()
        return {"provider_id": provider_id, "items": items, **prospective_extras,
                **({"provider_label": label} if label and label != provider_id else {})}
    except Exception as error:
        logger.warning("[CompanionV2] 外部记忆桥回退召回未注入 error_type=%s", type(error).__name__)
        return None


async def prepare_background_external_memory(native_context, application, context, *,
                                             query="", purpose="recall", limit=8, max_chars=2400):
    """Background task (proactive/diary/reflect) read bridge, kept intact even when handles_model_memory=True."""
    registry = memory_provider_registry(native_context)
    if registry is not None and registry.select("read") is not None:
        return await _read_external_memory(
            native_context, application, context,
            query=query,
            purpose=purpose,
            respect_model_memory_owner=False,
            limit=limit,
            max_chars=max_chars,
        )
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
        # A successful, empty read still identifies the provider to the drawer.
        # The proactive service only injects nonempty items into model context.
        if not material:
            return None
        result = {"provider_id": material["provider_id"], "items": material.get("items") or []}
        if isinstance(material.get("provider_label"), str) and material["provider_label"].strip():
            result["provider_label"] = material["provider_label"].strip()
        for extra_key in ("open_loops", "shared_idioms", "relational_glossary"):
            if extra_key in material:
                result[extra_key] = material[extra_key]
        return result

    return _read


async def dismiss_external_open_loop(
    native_context,
    application,
    context,
    *,
    loop_id: str,
    action: str = "forgotten",
    reason: str = "user_dismissed",
    provider_id: str = "",
) -> bool:
    """Authorized notification to an external memory provider to update an open loop (fails closed on ACL/auth errors)."""
    if not isinstance(loop_id, str) or not loop_id.strip():
        return False
    if native_context is None or application is None or context is None or context.scope.kind is not ScopeKind.PRIVATE:
        return False
    if context.audience.recipients != (context.actor.subject,):
        return False
    registry = memory_provider_registry(native_context)
    if registry is None:
        return False
    entry = None
    clean_provider_id = str(provider_id or "").strip()
    if clean_provider_id:
        try:
            entry = registry.select("write", provider_id=clean_provider_id)
        except TypeError:
            entries = getattr(registry, "_entries", None)
            candidate = entries.get(clean_provider_id) if isinstance(entries, Mapping) else None
            if (
                candidate is not None
                and getattr(candidate, "write", None) is not None
                and callable(getattr(registry, "active", None))
                and registry.active(candidate)
            ):
                entry = candidate
        if entry is None:
            # Explicit provider_id must fail closed: never forward one provider's
            # loop_id and lease to a different active write provider.
            return False
    else:
        entry = registry.select("write")
    if entry is None or not getattr(entry, "linked_memory_read", False):
        return False
    normalized_action = str(action or "forgotten").strip().lower()
    if normalized_action == "dismiss":
        normalized_action = "forgotten"
    try:
        access = getattr(getattr(getattr(application, "memory", None), "writer", None), "access", None)
        if access is None:
            return False
        access.check(context)
        payload = {
            "schema": PROVIDER_API_VERSION,
            "source_plugin": SOURCE_PLUGIN,
            "kind": "open_loop_lifecycle",
            "purpose": "recall",
            "action": normalized_action,
            "loop_id": loop_id.strip()[:120],
            "memory_id": loop_id.strip()[:120],
            "reason": str(reason or "user_dismissed")[:80],
            "context": memory_context_document(context),
        }
        # Fail CLOSED on authorization/consent errors — NEVER swallow exceptions and still invoke write.
        payload = authorize_memory_request(application, context, registry, entry, payload)
        result = await registry.invoke(entry, "write", payload)
        validate_memory_request(registry, payload)
        access.check(context)
        if isinstance(result, Mapping):
            return bool(result.get("ok") or result.get("memory_id") or result.get("id"))
        if isinstance(result, str):
            return bool(result.strip())
        return bool(result)
    except Exception as error:
        logger.debug("[CompanionV2] 外部前瞻条目淡忘联动拒绝或跳过 error_type=%s", type(error).__name__)
        return False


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
    core_items = [
        sanitized
        for raw_item in (material.get("items") or ())
        if (sanitized := _sanitize_external_item(raw_item)) is not None
    ]
    if not core_items:
        return ""
    payload = json.dumps({"provider_id": material["provider_id"], "items": core_items},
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

def _effective_config_default_persona(cfg: Mapping) -> tuple[bool, str | None]:
    """Read the conversation's effective default persona from AstrBot's ``get_config(umo=...)``.

    Follows AstrBot's exact precedence (``agent`` -> ``agent_runner`` ->
    ``provider_settings.default_personality``), matching
    :func:`companion_v2.adapters.astrbot.native.configured_default_persona_id`
    while keeping ``"[%None]"`` distinct from ``"default"`` / omitted keys.
    """
    agent = cfg.get("agent")
    if isinstance(agent, Mapping) and agent:
        agent_cfg = agent.get("config")
        if isinstance(agent_cfg, Mapping):
            if agent.get("runtime") == "astrbot":
                persona = agent_cfg.get("persona")
                has_key = isinstance(persona, Mapping) and "persona_id" in persona
                selected = persona.get("persona_id") if has_key else None
            else:
                has_key = "persona_id" in agent_cfg
                selected = agent_cfg.get("persona_id") if has_key else None
            if has_key:
                if isinstance(selected, str) and selected.strip():
                    return True, selected.strip()
                return True, "default"
    runner = cfg.get("agent_runner")
    if isinstance(runner, Mapping) and runner:
        runner_cfg = runner.get("config")
        if isinstance(runner_cfg, Mapping):
            if runner.get("runner_type") == "local":
                persona = runner_cfg.get("persona")
                has_key = isinstance(persona, Mapping) and "persona_id" in persona
                selected = persona.get("persona_id") if has_key else None
            else:
                has_key = "persona_id" in runner_cfg
                selected = runner_cfg.get("persona_id") if has_key else None
            if has_key:
                if isinstance(selected, str) and selected.strip():
                    return True, selected.strip()
                return True, "default"
    provider_settings = cfg.get("provider_settings")
    if isinstance(provider_settings, Mapping) and "default_personality" in provider_settings:
        selected = provider_settings.get("default_personality")
        if isinstance(selected, str) and selected.strip():
            return True, selected.strip()
        return True, "default"
    return False, None


def _persona_manager_default_id(native_context) -> str | None:
    """Resolve AstrBot's concrete ``default`` persona from ``persona_manager``."""
    manager = getattr(native_context, "persona_manager", None)
    if manager is None:
        return None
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
    return None


def resolve_default_persona_id(native_context, member, *, umo: str | None = None) -> str | None:
    """Resolve the conversation's effective default persona ID for a ``[%None]`` binding.

    Strictly checks the conversation's effective AstrBot configuration
    (``native_context.get_config(umo=...)``) BEFORE global ``persona_manager`` defaults:
    - An explicit persona in the conversation's effective config always wins over global defaults.
    - An explicit ``"[%None]"`` in the conversation's effective config fails closed (``None``).
    - ``"default"`` (or omitted persona config) delegates to ``persona_manager``'s concrete default.
    - Missing/failing ``get_config`` or missing UMO fails closed (``None``).
    """
    if native_context is None or not isinstance(member, Mapping):
        return None
    effective_umo = ""
    if isinstance(umo, str) and umo.strip():
        effective_umo = umo.strip()
    else:
        member_session = member.get("session_id")
        if isinstance(member_session, str) and ":FriendMessage:" in member_session.strip():
            effective_umo = member_session.strip()
        else:
            platform = str(member.get("platform") or "").strip()
            native_account = str(member.get("native_account_id") or "").strip()
            if platform and native_account:
                effective_umo = f"{platform}:FriendMessage:{native_account}"
    if not effective_umo:
        return None
    getter = getattr(native_context, "get_config", None)
    if not callable(getter):
        return None
    try:
        cfg = getter(umo=effective_umo)
    except Exception:
        return None
    if not isinstance(cfg, Mapping):
        return None
    explicit, selected = _effective_config_default_persona(cfg)
    if selected == "[%None]":
        return None
    if selected and selected != "default":
        return selected
    if explicit and selected == "default":
        return _persona_manager_default_id(native_context)
    return _persona_manager_default_id(native_context)


def resolve_linked_memory_scope_checked(
    application,
    session_id: str,
    *,
    purpose: str = "recall",
    account_id: str = "",
    role_id: str = "",
) -> tuple[dict | None, str]:
    """Resolve the live revocable linked memory scope for one private AstrBot UMO with denial reason.

    Fail-closed: requires a **host-verified** private session, live account instance,
    and current role from ``application.private_account_link_active_binding(member)``.
    Caller-supplied ``session_id`` / ``account_id`` / ``role_id`` can only narrow or be
    rejected on mismatch — they NEVER bypass host confirmation or widen read permissions.
    """
    if application is None or not isinstance(session_id, str):
        return None, "invalid_request"
    if purpose not in ("recall", "summary"):
        return None, "invalid_request"
    if not isinstance(account_id, str) or not isinstance(role_id, str):
        return None, "invalid_request"
    requested_account_id = account_id.strip()
    requested_role_id = role_id.strip()
    if len(requested_account_id) > 160 or len(requested_role_id) > 160:
        return None, "invalid_request"
    sid = session_id.strip()
    if ":FriendMessage:" not in sid:
        return None, "non_private_session"
    platform, raw_session_tail = sid.split(":FriendMessage:", 1)
    platform = platform.strip()
    raw_session_tail = raw_session_tail.strip()
    if not platform or not raw_session_tail:
        return None, "invalid_request"
    runtime = getattr(application, "runtime", None)
    resolve = getattr(application, "private_account_link_resolve", None)
    active_binding_fn = getattr(application, "private_account_link_active_binding", None)
    if runtime is None or not callable(resolve):
        return None, "host_unavailable"
    if not callable(active_binding_fn):
        return None, "host_session_unverified"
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

    # Collect members on the target platform across linked groups with memory sharing enabled.
    # Never assume raw_session_tail == native_account_id (e.g. wechat_native session keys);
    # instead verify every candidate strictly against host-confirmed active session bindings.
    candidates = []
    for group in groups:
        if not isinstance(group, Mapping):
            continue
        memory_cfg = group.get("memory")
        if not isinstance(memory_cfg, Mapping) or memory_cfg.get("enabled") is not True:
            continue
        for member in group.get("members") or ():
            if isinstance(member, Mapping) and member.get("platform") == platform:
                candidates.append((group, dict(member)))
    if not candidates:
        return None, "link_revoked"

    filtered = []
    saw_persona_mismatch = False
    saw_role_mismatch = False
    saw_account_mismatch = False
    saw_account_unavailable = False
    saw_access_denied = False
    saw_unconfirmed_for_peer = False
    for group, member in candidates:
        try:
            active_binding = active_binding_fn(member)
        except Exception:
            active_binding = None
        is_same_native_peer = str(member.get("native_account_id") or "") == raw_session_tail
        if not isinstance(active_binding, Mapping):
            if is_same_native_peer:
                saw_unconfirmed_for_peer = True
            continue
        if active_binding.get("ok") is False:
            reason = str(active_binding.get("reason") or "").strip()
            bound_sid = str(active_binding.get("session_id") or "").strip()
            if bound_sid == sid or (not bound_sid and is_same_native_peer):
                if reason == "persona_switched":
                    saw_persona_mismatch = True
                elif reason == "account_instance_unavailable":
                    saw_account_unavailable = True
                elif reason == "access_denied":
                    saw_access_denied = True
                else:
                    saw_unconfirmed_for_peer = True
            continue

        confirmed_sid = str(active_binding.get("session_id") or "").strip()
        if not confirmed_sid:
            if is_same_native_peer:
                saw_unconfirmed_for_peer = True
            continue
        if confirmed_sid != sid:
            continue

        confirmed_account_id = str(active_binding.get("account_id") or "").strip()
        confirmed_bot_id = str(active_binding.get("bot_id") or "").strip()
        confirmed_owner_bot_id = str(active_binding.get("owner_bot_id") or confirmed_account_id).strip()
        confirmed_role_id = str(active_binding.get("role_id") or "").strip()
        if (
            not confirmed_account_id
            or not confirmed_bot_id
            or not confirmed_owner_bot_id
            or confirmed_owner_bot_id == "self"
            or not confirmed_role_id
        ):
            saw_unconfirmed_for_peer = True
            continue
        if (
            confirmed_account_id != str(member.get("account_id") or "")
            or confirmed_bot_id != str(member.get("bot_id") or "")
        ):
            saw_account_mismatch = True
            continue
        if requested_account_id and requested_account_id not in (confirmed_account_id, confirmed_owner_bot_id):
            saw_account_mismatch = True
            continue
        if confirmed_role_id != str(member.get("role_id") or ""):
            saw_persona_mismatch = True
            continue
        if requested_role_id and requested_role_id != confirmed_role_id:
            saw_role_mismatch = True
            continue
        filtered.append((group, member, dict(active_binding)))

    if not filtered:
        if saw_persona_mismatch:
            return None, "persona_switched"
        if saw_role_mismatch:
            return None, "role_mismatch"
        if saw_account_mismatch:
            return None, "account_instance_mismatch"
        if saw_account_unavailable:
            return None, "account_instance_unavailable"
        if saw_access_denied:
            return None, "access_denied"
        if saw_unconfirmed_for_peer:
            return None, "session_unconfirmed"
        return None, "link_revoked"
    if len(filtered) > 1:
        return None, "scope_ambiguous"

    _matched_group, matched_member, active_binding = filtered[0]
    confirmed_sid = str(active_binding["session_id"]).strip()
    confirmed_account_id = str(active_binding["account_id"]).strip()
    confirmed_bot_id = str(active_binding["bot_id"]).strip()
    confirmed_owner_bot_id = str(active_binding.get("owner_bot_id") or confirmed_account_id).strip()
    confirmed_role_id = str(active_binding["role_id"]).strip()
    confirmed_scope_key = str(active_binding.get("scope_key") or "").strip()
    confirmed_conv_id = str(active_binding.get("conversation_id") or "").strip()
    raw_conn_gen = active_binding.get("connection_generation")
    confirmed_conn_gen = raw_conn_gen if type(raw_conn_gen) is int else None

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

    ctx_scope = context.scope
    ctx_sid = f"{ctx_scope.platform}:FriendMessage:{ctx_scope.session_id}"
    if ctx_sid != sid or ctx_sid != confirmed_sid:
        return None, "session_unconfirmed"
    if (
        str(getattr(ctx_scope, "account_id", "") or "") != confirmed_account_id
        or str(getattr(ctx_scope, "bot_id", "") or "") != confirmed_bot_id
    ):
        return None, "account_instance_mismatch"
    ctx_scope_key = str(getattr(ctx_scope, "key", "") or "")
    ctx_conv_id = str(getattr(ctx_scope, "conversation_id", "") or "")
    if confirmed_scope_key and ctx_scope_key and ctx_scope_key != confirmed_scope_key:
        return None, "session_unconfirmed"
    if confirmed_conv_id and ctx_conv_id and ctx_conv_id != confirmed_conv_id:
        return None, "session_unconfirmed"

    role_binding = getattr(context, "role_binding", None)
    role_obj = getattr(role_binding, "role", None)
    resolved_role_id = str(getattr(role_obj, "subject_id", "") or matched_member.get("role_id") or "")
    role_binding_revision = getattr(role_binding, "revision", None)
    if resolved_role_id != confirmed_role_id:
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
        if code == "account_link_memory_scope_unavailable":
            return None, "account_instance_unavailable"
        return None, code or "access_denied"
    except Exception:
        return None, "scope_unavailable"

    if not isinstance(scope, dict) or not scope.get("group_id"):
        return None, "link_revoked"

    reader_member = next(
        (
            m for m in (scope.get("members") or ())
            if isinstance(m, Mapping)
            and m.get("session_id") == confirmed_sid
            and m.get("account_id") == confirmed_account_id
            and m.get("bot_id") == confirmed_bot_id
            and m.get("role_id") == confirmed_role_id
        ),
        None,
    )
    if reader_member is None:
        return None, "session_unconfirmed"
    reader_mem_identity = reader_member.get("memory_identity")
    reader_owner_bot_id = (
        str(reader_mem_identity.get("owner_bot_id") or "").strip()
        if isinstance(reader_mem_identity, Mapping)
        else ""
    )
    if not reader_owner_bot_id or reader_owner_bot_id != confirmed_owner_bot_id:
        return None, "account_instance_mismatch"

    result = dict(scope)
    result.setdefault("acl_revision", result.get("revision", 0))
    result["session_id"] = confirmed_sid
    result["account_id"] = confirmed_account_id
    result["bot_id"] = confirmed_bot_id
    result["owner_bot_id"] = confirmed_owner_bot_id
    result["role_id"] = confirmed_role_id
    if type(role_binding_revision) is int:
        result["role_binding_revision"] = role_binding_revision
    elif type(active_rev) is int:
        result["role_binding_revision"] = active_rev
    if confirmed_scope_key:
        result["scope_key"] = confirmed_scope_key
    if confirmed_conv_id:
        result["conversation_id"] = confirmed_conv_id
    if confirmed_conn_gen is not None:
        result["connection_generation"] = confirmed_conn_gen
    persona_id = str(result.get("persona_id") or "")
    if persona_id.startswith(DEFAULT_PERSONA_PREFIX):
        default_persona_fn = getattr(application, "private_account_link_default_persona", None)
        if not callable(default_persona_fn):
            return None, "persona_switched"
        try:
            resolved_default = default_persona_fn({**matched_member, "session_id": confirmed_sid})
        except Exception:
            resolved_default = None
        if not isinstance(resolved_default, str) or not resolved_default.strip():
            return None, "persona_switched"
        clean_default = resolved_default.strip()
        if persona_id != f"{DEFAULT_PERSONA_PREFIX}{clean_default}]":
            return None, "persona_switched"
        result["default_persona_id"] = clean_default
    return result, ""


def resolve_linked_memory_scope_for_application(
    application,
    session_id: str,
    *,
    purpose: str = "recall",
    account_id: str = "",
    role_id: str = "",
):
    """Resolve the live revocable linked memory scope for one private AstrBot UMO.

    Returns a pure JSON-serializable dict ONLY when ``session_id`` maps to a
    host-verified private session, live account instance, and current role inside
    a linked group with ``memory.enabled == True``.
    """
    scope, _reason = resolve_linked_memory_scope_checked(
        application,
        session_id,
        purpose=purpose,
        account_id=account_id,
        role_id=role_id,
    )
    return scope


def resolve_linked_memory_scope_for_session_checked(
    controller,
    session_id: str,
    *,
    purpose: str = "recall",
    account_id: str = "",
    role_id: str = "",
) -> tuple[dict | None, str]:
    """Resolve a live revocable linked memory scope with denial reason from an active host controller."""
    if controller is None or getattr(controller, "_terminated", False):
        return None, "host_stopped"
    session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
    application = getattr(session, "application", None) if session is not None else None
    if application is None:
        return None, "host_unavailable"
    return resolve_linked_memory_scope_checked(
        application,
        session_id,
        purpose=purpose,
        account_id=account_id,
        role_id=role_id,
    )


def resolve_linked_memory_scope_for_session(
    controller,
    session_id: str,
    *,
    purpose: str = "recall",
    account_id: str = "",
    role_id: str = "",
):
    """Resolve a live revocable linked memory scope from an active host controller."""
    scope, _reason = resolve_linked_memory_scope_for_session_checked(
        controller,
        session_id,
        purpose=purpose,
        account_id=account_id,
        role_id=role_id,
    )
    return scope
