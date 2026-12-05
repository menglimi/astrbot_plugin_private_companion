"""Authenticated Dashboard Web API for Persona Prompt A/B Sandbox (灵性对比沙盒).

Strictly self-contained and side-effect-free: compares Variant A (the active
role's saved ``system.prompts`` overrides) against Variant B (candidate preset
or custom edits) with exact assembled prompt diff, estimated tokens, KV-cache
prefix fingerprint, and optional 1-click static assembly dry-run preview with
ZERO effect on live chat history or message deliveries.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from typing import Any

from astrbot.api.web import request
from companion_v2.execution.models import TaskError
from companion_v2.foundation.outcome import Outcome
from companion_v2.system_prompts.catalog import ENTRIES, FIELD_DEFAULTS
from companion_v2.system_prompts.preview import (
    DIRECTOR_PRESET_PROMPTS,
    SOUL_SANDBOX_PRESETS,
    build_preview,
    compare_prompt_variants,
    scene_override_keys_map,
)

from .management_identity import current_request_username, require_controller_management_operator


logger = logging.getLogger(__name__)

PREFIX = "/astrbot_plugin_private_companion/soul-sandbox"
MAX_REQUEST_BYTES = 512 * 1024


def _outcome_response(outcome):
    try:
        from .web_api import outcome_response
        return outcome_response(outcome)
    except ImportError:
        if outcome.is_success:
            return {"status": "ok", "data": outcome.value}
        return {"status": "error", "data": {"code": outcome.failure.code, "reason": outcome.failure.reason}}


def _strict_json_loads(raw: bytes) -> Any:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate field")
            result[key] = value
        return result

    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite")),
    )


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _normalize_history_sync(raw_history: Any) -> list[dict[str, Any]]:
    parsed = raw_history
    if isinstance(raw_history, str):
        text = raw_history.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except ValueError:
            return []
    if not isinstance(parsed, list):
        return []
    result: list[dict[str, Any]] = []
    for item in parsed:
        if isinstance(item, dict):
            result.append(dict(item))
        elif hasattr(item, "model_dump") and callable(item.model_dump):
            dumped = item.model_dump()
            if isinstance(dumped, dict):
                result.append(dumped)
        elif hasattr(item, "__dict__"):
            result.append(dict(vars(item)))
    return result


def _summarize_conversations_sync(raw_entries: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for fallback_umo, conv in raw_entries:
        if conv is None:
            continue
        cid = str(getattr(conv, "cid", "") or getattr(conv, "conversation_id", "") or "").strip()
        if not cid:
            continue
        conv_umo = str(
            getattr(conv, "user_id", "")
            or getattr(conv, "unified_msg_origin", "")
            or fallback_umo
            or ""
        ).strip()
        if not conv_umo:
            continue
        raw_hist = getattr(conv, "history", "[]")
        msg_count = len(raw_hist) if isinstance(raw_hist, list) else len(_normalize_history_sync(raw_hist))
        seen[(conv_umo, cid)] = {
            "umo": conv_umo,
            "cid": cid,
            "title": str(getattr(conv, "title", "") or cid),
            "message_count": msg_count,
            "updated_at": str(getattr(conv, "updated_at", "") or getattr(conv, "created_at", "") or ""),
        }
    return sorted(seen.values(), key=lambda row: (row["updated_at"], row["umo"], row["cid"]), reverse=True)


async def _list_sandbox_conversations(controller: Any) -> list[dict[str, Any]]:
    """Read-only discovery of available host conversations without cross-module coupling."""
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    if conv_mgr is None:
        return []

    raw_entries: list[tuple[str, Any]] = []
    get_convs = getattr(conv_mgr, "get_conversations", None)
    get_curr = getattr(conv_mgr, "get_curr_conversation_id", None)
    get_conv = getattr(conv_mgr, "get_conversation", None)

    if callable(get_convs):
        try:
            all_convs = await _maybe_await(get_convs())
            if isinstance(all_convs, list):
                for conv in all_convs:
                    raw_entries.append(("", conv))
        except (TypeError, Exception):
            pass

    session_map = getattr(conv_mgr, "session_conversations", None)
    umo_candidates: list[str] = []
    if isinstance(session_map, dict):
        umo_candidates.extend(str(k) for k in session_map.keys() if isinstance(k, str) and k)

    settings = getattr(controller, "settings", None)
    for target in getattr(settings, "all_targets", ()) or ():
        umo = getattr(target, "unified_msg_origin", None) or getattr(target, "umo", None)
        if isinstance(umo, str) and umo and umo not in umo_candidates:
            umo_candidates.append(umo)

    for umo in umo_candidates:
        convs = []
        if callable(get_convs):
            try:
                loaded = await _maybe_await(get_convs(umo))
                if isinstance(loaded, list):
                    convs = loaded
            except Exception:
                convs = []
        if not convs and callable(get_curr) and callable(get_conv):
            try:
                cid = await _maybe_await(get_curr(umo))
                if isinstance(cid, str) and cid:
                    try:
                        conv = await _maybe_await(get_conv(umo, cid, create_if_not_exists=False))
                    except TypeError:
                        conv = await _maybe_await(get_conv(umo, cid))
                    if conv is not None:
                        convs = [conv]
            except Exception:
                pass
        for conv in convs:
            raw_entries.append((umo, conv))

    return await asyncio.to_thread(_summarize_conversations_sync, raw_entries)


async def _load_sandbox_history_window(controller: Any, umo: str, cid: str, window_turns: int) -> list[dict[str, Any]]:
    context = getattr(controller, "context", None)
    conv_mgr = getattr(context, "conversation_manager", None) if context is not None else None
    if conv_mgr is None:
        return []
    resolved_cid = cid.strip()
    if not resolved_cid:
        get_curr = getattr(conv_mgr, "get_curr_conversation_id", None)
        if callable(get_curr):
            found = await _maybe_await(get_curr(umo))
            if isinstance(found, str):
                resolved_cid = found.strip()
    if not resolved_cid:
        return []
    get_conv = getattr(conv_mgr, "get_conversation", None)
    if not callable(get_conv):
        return []
    try:
        try:
            conv = await _maybe_await(get_conv(umo, resolved_cid, create_if_not_exists=False))
        except TypeError:
            conv = await _maybe_await(get_conv(umo, resolved_cid))
    except Exception:
        return []
    if conv is None:
        return []
    messages = await asyncio.to_thread(_normalize_history_sync, getattr(conv, "history", "[]"))
    bounded = max(1, min(int(window_turns), 40))
    return messages[-bounded:]


class SoulSandboxWebAPI:
    """Expose strictly side-effect-free A/B prompt comparison and static dry-run preview routes."""

    def __init__(self, controller: Any) -> None:
        self.controller = controller

    def routes(self):
        return [
            (PREFIX + "/presets", self.presets, ["GET"], "List prompt sandbox presets, scenes, and windows"),
            (PREFIX + "/compare", self.compare, ["POST"], "Compare Variant A vs Variant B prompts side-by-side"),
            (PREFIX + "/dry-run", self.dry_run, ["POST"], "Run side-effect-free static prompt assembly dry-run preview"),
        ]

    def _require_operator_sync(self, username: Any) -> str:
        require_controller_management_operator(self.controller, username)
        if getattr(self.controller, "_terminated", False):
            raise TaskError("staging_host_terminated", "plugin is stopped")
        return str(username or "").strip()

    async def _require_operator(self) -> str:
        username = current_request_username(request)
        return await asyncio.to_thread(self._require_operator_sync, username)

    async def _parse_body(self) -> dict[str, Any]:
        raw = await request.body()
        if len(raw) > MAX_REQUEST_BYTES:
            raise ValueError("request too large")
        doc = _strict_json_loads(raw) if raw and raw.strip() else {}
        if type(doc) is not dict:
            raise ValueError("object required")
        return doc

    async def _load_history_window(self, doc: dict[str, Any]) -> list[dict[str, Any]]:
        inline = doc.get("history_window")
        if isinstance(inline, list):
            return [dict(item) for item in inline if isinstance(item, dict)][:40]
        umo = str(doc.get("umo") or "").strip()
        cid = str(doc.get("cid") or "").strip()
        if not umo:
            return []
        window_size = int(doc.get("window_turns") or 12)
        return await _load_sandbox_history_window(self.controller, umo, cid, window_size)

    async def presets(self):
        try:
            await self._require_operator()
            conversations = await _list_sandbox_conversations(self.controller)
            scenes = [{"key": s["key"], "label": s["label"]} for s in build_preview()]
            editable_items = [
                {"key": entry.key, "label": entry.label, "group": entry.group}
                for entry in ENTRIES
            ]
            return {
                "status": "ok",
                "data": {
                    "presets": list(SOUL_SANDBOX_PRESETS),
                    "director_defaults": dict(DIRECTOR_PRESET_PROMPTS),
                    "scenes": scenes,
                    "conversations": conversations[:50],
                    "editable_keys": sorted(FIELD_DEFAULTS.keys()),
                    "editable_items": editable_items,
                    "scene_override_keys": scene_override_keys_map(),
                },
            }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))

    async def compare(self):
        try:
            await self._require_operator()
            doc = await self._parse_body()
            scene_key = str(doc.get("scene_key") or "contact").strip()
            variant_a = doc.get("variant_a_prompts") if isinstance(doc.get("variant_a_prompts"), dict) else None
            variant_b = doc.get("variant_b_prompts") if isinstance(doc.get("variant_b_prompts"), dict) else None
            preset = str(doc.get("variant_b_preset") or "").strip()
            proactive_purpose = str(doc.get("proactive_purpose") or "chat").strip()
            history_window = await self._load_history_window(doc)
            result = await asyncio.to_thread(
                compare_prompt_variants,
                scene_key=scene_key,
                variant_a_prompts=variant_a,
                variant_b_prompts=variant_b,
                variant_b_preset=preset,
                history_window=history_window,
                proactive_purpose=proactive_purpose,
                variant_a_label=str(doc.get("variant_a_label") or "方案 A · 当前角色提示词"),
                variant_b_label=str(doc.get("variant_b_label") or "方案 B · 候选提示词"),
            )
            return {"status": "ok", "data": result}
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, UnicodeError):
            return _outcome_response(Outcome.failed("soul_sandbox_request_invalid", "invalid soul sandbox compare request"))

    async def dry_run(self):
        """Perform a strictly read-only static assembly preview without touching live history or deliveries."""
        try:
            await self._require_operator()
            doc = await self._parse_body()
            scene_key = str(doc.get("scene_key") or "contact").strip()
            variant_a = doc.get("variant_a_prompts") if isinstance(doc.get("variant_a_prompts"), dict) else None
            variant_b = doc.get("variant_b_prompts") if isinstance(doc.get("variant_b_prompts"), dict) else None
            preset = str(doc.get("variant_b_preset") or "director_compact").strip()
            proactive_purpose = str(doc.get("proactive_purpose") or "chat").strip()
            sample_user_input = str(doc.get("sample_input") or "").strip()
            history_window = await self._load_history_window(doc)
            if sample_user_input:
                history_window = [*history_window, {"role": "user", "content": sample_user_input}]

            comparison = await asyncio.to_thread(
                compare_prompt_variants,
                scene_key=scene_key,
                variant_a_prompts=variant_a,
                variant_b_prompts=variant_b,
                variant_b_preset=preset,
                history_window=history_window,
                proactive_purpose=proactive_purpose,
                variant_a_label=str(doc.get("variant_a_label") or "方案 A · 当前角色提示词"),
                variant_b_label=str(doc.get("variant_b_label") or "方案 B · 候选提示词"),
            )

            dry_run_preview = {
                "mode": "static_assembly_preview",
                "side_effects": "none",
                "live_history_untouched": True,
                "deliveries_sent": 0,
                "variant_a_summary": (
                    f"方案 A（约 {comparison['variant_a']['estimated_tokens']} Token，"
                    f"前缀指纹 {comparison['variant_a']['system_hash_short']}）已完成静态拼装预览。"
                ),
                "variant_b_summary": (
                    f"方案 B（约 {comparison['variant_b']['estimated_tokens']} Token，"
                    f"前缀指纹 {comparison['variant_b']['system_hash_short']}）已完成静态拼装预览。"
                ),
                "token_savings": -int(comparison["diff"]["token_delta"]),
                "kv_cache_status": comparison["diff"]["kv_cache_status"],
                "kv_cache_summary": comparison["diff"]["kv_cache_summary"],
            }
            return {
                "status": "ok",
                "data": {
                    "comparison": comparison,
                    "dry_run": dry_run_preview,
                },
            }
        except TaskError as error:
            return _outcome_response(Outcome.failed(error.code, str(error)))
        except (ValueError, TypeError, UnicodeError):
            return _outcome_response(Outcome.failed("soul_sandbox_request_invalid", "invalid soul sandbox dry-run request"))
