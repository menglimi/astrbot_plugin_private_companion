"""Read-only foreground private turn prefix capture for Reactive-Prefix Continuation.

Extracts the exact ``[tools + system_prompt + begin_dialogs + history_turns]``
from AstrBot's assembled ``ProviderRequest`` without ever mutating ``req`` or
leaking host SDK types into ``companion_v2``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import hashlib
from inspect import isawaitable
import re
from typing import Any

from companion_v2.proactive.cache_sharing import (
    extract_begin_dialogs,
    normalize_multi_turn_messages,
    sanitize_begin_dialog_content,
)
from companion_v2.proactive.reactive_continuation import (
    MAX_REACTIVE_HISTORY_TURNS,
    sanitize_tool_definitions,
)


_EPHEMERAL_TAG_NAMES = (
    r"companion_scene|companion_v2_context|proactive_moment|"
    r"companion_v2_native_functional_command|private_companion_context|system_reminder"
)
_EPHEMERAL_CONTEXT_MARKER_RE = re.compile(
    rf"<\s*(?:{_EPHEMERAL_TAG_NAMES})\b",
    re.IGNORECASE,
)
_EPHEMERAL_CONTEXT_BLOCK_RE = re.compile(
    rf"<\s*(?P<tag>{_EPHEMERAL_TAG_NAMES})\b[^>]*>[\s\S]*?<\s*/\s*(?P=tag)\s*>",
    re.IGNORECASE,
)


def _is_temp_item(item: Any) -> bool:
    """True when an AstrBot message or content part is marked temporary/ephemeral."""
    if isinstance(item, Mapping):
        return bool(
            item.get("_no_save")
            or item.get("_is_begin_dialog")
            or item.get("_synthetic_source") == "begin_dialogs"
            or item.get("_temp")
            or item.get("is_temp")
        )
    return bool(
        getattr(item, "_no_save", False)
        or getattr(item, "_is_begin_dialog", False)
        or getattr(item, "_synthetic_source", None) == "begin_dialogs"
        or getattr(item, "_temp", False)
        or getattr(item, "is_temp", False)
    )


def _message_text(message: Any) -> str:
    """Extract clean plain text from an AstrBot context message (dict or object) read-only."""
    if _is_temp_item(message):
        return ""
    if isinstance(message, Mapping):
        content = message.get("content")
    else:
        content = getattr(message, "content", None)
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, (list, tuple)):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, Mapping):
                if _is_temp_item(item):
                    continue
                if item.get("type") in ("text", "input_text", "output_text", None):
                    txt = item.get("text")
                    if isinstance(txt, str) and txt.strip():
                        parts.append(txt.strip())
            else:
                if _is_temp_item(item):
                    continue
                txt = getattr(item, "text", None)
                if isinstance(txt, str) and txt.strip():
                    parts.append(txt.strip())
        return "\n".join(parts).strip()
    return ""


def _message_role(message: Any) -> str:
    if isinstance(message, Mapping):
        role = message.get("role")
    else:
        role = getattr(message, "role", None)
    return str(role or "").strip().lower()


def _extract_tool_definitions(req: Any) -> tuple[dict[str, Any], ...]:
    func_tool = getattr(req, "func_tool", None)
    raw_tools = getattr(func_tool, "tools", None) if func_tool is not None else None
    if not raw_tools or not isinstance(raw_tools, (list, tuple)):
        return ()
    collected: list[dict[str, Any]] = []
    for tool in raw_tools:
        if tool is None:
            continue
        if isinstance(tool, Mapping):
            if tool.get("active", True) is False:
                continue
            name = tool.get("name")
            desc = tool.get("description", "")
            params = tool.get("parameters")
        else:
            if getattr(tool, "active", True) is False:
                continue
            name = getattr(tool, "name", None)
            desc = getattr(tool, "description", "")
            params = getattr(tool, "parameters", None)
        if not isinstance(name, str) or not name.strip():
            continue
        collected.append({
            "name": name.strip(),
            "description": str(desc or ""),
            "parameters": params if isinstance(params, Mapping) else {"type": "object", "properties": {}},
        })
    return sanitize_tool_definitions(collected)


def _strip_leading_begin_dialogs(
    history_turns: list[tuple[str, str]],
    begin_dialogs: tuple[tuple[str, str], ...],
) -> list[tuple[str, str]]:
    """Avoid duplicating ``begin_dialogs`` when AstrBot already prepended them to ``req.contexts``."""
    if not history_turns or not begin_dialogs:
        return history_turns
    count = len(begin_dialogs)
    if len(history_turns) < count:
        return history_turns
    for idx in range(count):
        if history_turns[idx][0] != begin_dialogs[idx][0]:
            return history_turns
        candidate_norm = sanitize_begin_dialog_content(
            history_turns[idx][1], preserve_split_marker=True,
        ).strip()
        if candidate_norm != begin_dialogs[idx][1].strip():
            return history_turns
    return history_turns[count:]


def _extract_history_turns(
    req: Any,
    *,
    begin_dialogs: tuple[tuple[str, str], ...] = (),
) -> tuple[tuple[str, str], ...]:
    contexts = getattr(req, "contexts", None)
    if not contexts or not isinstance(contexts, (list, tuple)):
        return ()
    from companion_v2.conversation.begin_dialogs_isolation import (
        is_begin_dialogs_boundary_message,
        strip_synthetic_begin_dialogs,
    )

    filtered_contexts = strip_synthetic_begin_dialogs(
        contexts,
        known_examples=begin_dialogs,
    )
    extracted: list[tuple[str, str]] = []
    prev_msg: Any = None
    for msg in filtered_contexts:
        is_temp = _is_temp_item(msg)
        is_boundary = is_begin_dialogs_boundary_message(msg, prev_message=prev_msg)
        prev_msg = msg
        if is_temp or is_boundary:
            continue
        role = _message_role(msg)
        if role not in ("user", "assistant"):
            continue
        text = _message_text(msg)
        if not text:
            continue
        if role == "user" and _EPHEMERAL_CONTEXT_MARKER_RE.search(text):
            # Strip ephemeral per-turn injected context wrapper if present alongside real user input.
            cleaned = _EPHEMERAL_CONTEXT_BLOCK_RE.sub("", text).strip()
            if not cleaned:
                continue
            text = cleaned
        extracted.append((role, text))
    trimmed = _strip_leading_begin_dialogs(extracted, begin_dialogs)
    return normalize_multi_turn_messages(trimmed, max_turns=MAX_REACTIVE_HISTORY_TURNS)


def _extract_prompt_cache_key(req: Any, *, event: Any = None) -> tuple[str, bool]:
    """Return ``(prompt_cache_key, is_explicit)`` matching AstrBot's OpenAI routing key.

    1. Explicit ``req.prompt_cache_key`` or ``req.extra_body["prompt_cache_key"]`` returns
       ``(key, True)`` so downstream providers treat it as already verified on the foreground route.
    2. Otherwise, when AstrBot's ``req.conversation.cid`` is present, derive the exact same
       ``sha256(f"{cid}:{persona_id}")[:32]`` key that ``openai_source._apply_prompt_cache_key``
       computes, returning ``(derived_key, False)`` so host/relay gating stays fail-safe.
    """
    direct = getattr(req, "prompt_cache_key", None)
    if isinstance(direct, str) and direct.strip():
        return direct.strip()[:128], True
    extra_body = getattr(req, "extra_body", None)
    if isinstance(extra_body, Mapping):
        val = extra_body.get("prompt_cache_key")
        if isinstance(val, str) and val.strip():
            return val.strip()[:128], True
    conversation = getattr(req, "conversation", None)
    raw_cid = getattr(conversation, "cid", None) if conversation is not None else None
    if isinstance(raw_cid, str) and raw_cid.strip():
        cleaned_cid = raw_cid.strip()
        persona_id = None
        getter = getattr(event, "get_extra", None) if event is not None else None
        if callable(getter):
            try:
                persona_id = getter("_trace_persona_id")
            except Exception:
                persona_id = None
        if not persona_id:
            persona_id = getattr(conversation, "persona_id", None)
        persona_token = persona_id.strip() if isinstance(persona_id, str) else ""
        derived = hashlib.sha256(f"{cleaned_cid}:{persona_token}".encode("utf-8")).hexdigest()[:32]
        return derived, False
    return "", True


def _provider_id_from_object(provider: Any) -> str:
    """Extract a bounded single-line provider ID from an AstrBot provider object."""
    if provider is None:
        return ""
    meta = None
    metadata = getattr(provider, "meta", None)
    if callable(metadata):
        try:
            meta = metadata()
        except Exception:
            meta = None
    config = getattr(provider, "provider_config", None)
    config = config if isinstance(config, Mapping) else {}
    for candidate in (
        getattr(meta, "id", None) if meta is not None else None,
        config.get("id"),
        getattr(provider, "provider_id", None),
        getattr(provider, "id", None),
    ):
        if isinstance(candidate, str) and candidate.strip():
            return " ".join(candidate.split())[:128]
    return ""


def _direct_provider_id(
    req: Any,
    prepared: Mapping[str, Any] | None,
    *,
    event: Any = None,
    native_context: Any = None,
    provider_id: str | None = None,
) -> str:
    if isinstance(provider_id, str) and provider_id.strip():
        return " ".join(provider_id.split())[:128]
    getter = getattr(event, "get_extra", None) if event is not None else None
    if callable(getter):
        try:
            raw_prov = getter("selected_provider")
            if isinstance(raw_prov, str) and raw_prov.strip():
                selected = " ".join(raw_prov.split())[:128]
                by_id = getattr(native_context, "get_provider_by_id", None) if native_context is not None else None
                if callable(by_id):
                    try:
                        resolved = _provider_id_from_object(by_id(selected))
                        if resolved:
                            return resolved
                    except Exception:
                        pass
                return selected
        except Exception:
            pass
    if isinstance(prepared, Mapping):
        cand = prepared.get("provider_id")
        if isinstance(cand, str) and cand.strip():
            return " ".join(cand.split())[:128]
    req_prov = getattr(req, "provider_id", None)
    if isinstance(req_prov, str) and req_prov.strip():
        return " ".join(req_prov.split())[:128]
    return ""


async def resolve_foreground_provider_id(
    req: Any,
    prepared: Mapping[str, Any] | None,
    *,
    event: Any = None,
    native_context: Any = None,
) -> str:
    """Resolve the active foreground provider ID (matching ``core_reply_perception``)."""
    direct = _direct_provider_id(req, prepared, event=event, native_context=native_context)
    if direct or native_context is None:
        return direct
    umo = getattr(event, "unified_msg_origin", None) if event is not None else None
    resolver = getattr(native_context, "get_using_provider_async", None)
    if callable(resolver):
        try:
            result = resolver(umo=umo)
            provider = await asyncio.wait_for(result, timeout=1.0) if isawaitable(result) else result
            resolved = _provider_id_from_object(provider)
            if resolved:
                return resolved
        except Exception:
            pass
    sync_resolver = getattr(native_context, "get_using_provider", None)
    if callable(sync_resolver):
        try:
            return _provider_id_from_object(sync_resolver(umo=umo))
        except Exception:
            return ""
    return ""


def capture_foreground_reactive_prefix(
    req: Any,
    prepared: Mapping[str, Any] | None,
    *,
    event: Any = None,
    native_context: Any = None,
    provider_id: str | None = None,
) -> dict[str, Any] | None:
    """Build a read-only pure-Python payload for ``ProactiveContacts.record_reactive_prefix``."""
    if req is None or not isinstance(prepared, Mapping):
        return None
    if prepared.get("channel") != "private":
        return None
    role_instruction = prepared.get("instruction")
    if not isinstance(role_instruction, str) or not role_instruction.strip():
        return None

    raw_system = getattr(req, "system_prompt", None)
    system_prompt = raw_system if isinstance(raw_system, str) and raw_system.strip() else ""
    if not system_prompt:
        stable_inst = prepared.get("stable_prompt_instruction")
        if isinstance(stable_inst, str) and stable_inst.strip():
            system_prompt = stable_inst.strip()
        else:
            base_prompt, _ = extract_begin_dialogs(role_instruction, preserve_split_marker=True)
            system_prompt = base_prompt or role_instruction

    _, begin_dialogs = extract_begin_dialogs(role_instruction, preserve_split_marker=True)
    history_turns = _extract_history_turns(req, begin_dialogs=begin_dialogs)
    tool_definitions = _extract_tool_definitions(req)
    prompt_cache_key, prompt_cache_key_explicit = _extract_prompt_cache_key(req, event=event)
    resolved_provider_id = _direct_provider_id(
        req, prepared, event=event, native_context=native_context, provider_id=provider_id,
    )
    if not resolved_provider_id and native_context is not None:
        sync_resolver = getattr(native_context, "get_using_provider", None)
        if callable(sync_resolver):
            try:
                umo = getattr(event, "unified_msg_origin", None) if event is not None else None
                resolved_provider_id = _provider_id_from_object(sync_resolver(umo=umo))
            except Exception:
                resolved_provider_id = ""
    if prompt_cache_key and resolved_provider_id:
        ctx_obj = prepared.get("context")
        role_ref = getattr(getattr(ctx_obj, "role_binding", None), "role", None)
        role_subj = str(
            getattr(role_ref, "subject_id", None)
            or getattr(role_ref, "role_id", None)
            or prepared.get("role_id")
            or ""
        ).strip()
        if role_subj:
            from companion_v2.role_work.background_prefix import record_foreground_sticky_cache_key
            record_foreground_sticky_cache_key(
                role_subj,
                resolved_provider_id,
                prompt_cache_key,
                is_explicit=prompt_cache_key_explicit,
            )
    return {
        "system_prompt": system_prompt,
        "role_instruction": role_instruction,
        "begin_dialogs": begin_dialogs,
        "history_turns": history_turns,
        "tool_definitions": tool_definitions,
        "prompt_cache_key": prompt_cache_key,
        "prompt_cache_key_explicit": prompt_cache_key_explicit,
        "provider_id": resolved_provider_id,
    }


__all__ = ["capture_foreground_reactive_prefix", "resolve_foreground_provider_id"]
