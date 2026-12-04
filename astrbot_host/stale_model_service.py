"""Stale LLM provider scanner and atomic batch replacer across Companion V2 storage layers."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from companion_v2.conversation.media.review import DUAL_PROVIDER_FIELD, PROVIDER_FIELD as IMAGE_REVIEW_PROVIDER_FIELD
from companion_v2.execution.models import TaskError, encode as canonical_encode
from companion_v2.storage.codec import encode_timestamp
from companion_v2.storage.sqlite_tuning import apply_sidecar_pragmas

logger = logging.getLogger(__name__)

IMAGE_REVIEW_FIELDS = frozenset({IMAGE_REVIEW_PROVIDER_FIELD, DUAL_PROVIDER_FIELD})
LEGACY_INVALID_IMAGE_REVIEW_VALUES = frozenset({"astrbot_first"})
SEMANTIC_PROVIDER_FIELDS = (
    "analysis_provider",
    "vision_review_provider",
    "vision_review_fallback_provider",
)
RULE_PROVIDER_KEYS = ("provider_id", "provider", "target_provider")
_MULTI_PROVIDER_SPLIT_RE = re.compile(r"[\s,，;；\r\n]+")

VALID_SCOPES = frozenset({
    "configuration",
    "model_tasks",
    "replacement_rules",
    "image_review",
    "semantic_catalog",
    "global_defaults",
    "extensions",
    "together",
    "reality",
    "game",
})

_NON_TEXT_PROVIDER_TYPES = frozenset({
    "text_to_speech",
    "tts",
    "speech_to_text",
    "stt",
    "embedding",
    "rerank",
})


def _base_controller(controller: Any) -> Any:
    return getattr(controller, "controller", controller)


def _extract_provider_id(provider: Any) -> str:
    try:
        meta = provider.meta() if callable(getattr(provider, "meta", None)) else None
    except Exception:
        meta = None
    cfg = getattr(provider, "provider_config", None) or getattr(provider, "config", None)
    for candidate in (
        meta.get("id") if isinstance(meta, dict) else getattr(meta, "id", ""),
        cfg.get("id") if isinstance(cfg, dict) else getattr(cfg, "id", ""),
        getattr(provider, "provider_id", ""),
        getattr(provider, "id", ""),
    ):
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def _is_text_provider(provider: Any, expected_type: Any = None) -> bool:
    if expected_type is not None:
        try:
            from .bootstrap_provider import supported_text_provider

            return bool(supported_text_provider(provider, expected_type))
        except Exception:
            pass
    cfg = getattr(provider, "provider_config", None)
    if isinstance(cfg, dict):
        ptype = str(cfg.get("provider_type") or "").strip().lower()
        if ptype in _NON_TEXT_PROVIDER_TYPES:
            return False
    return callable(getattr(provider, "text_chat", None)) or not callable(getattr(provider, "get_audio", None))


def live_text_provider_ids(controller: Any, session: Any = None) -> list[str]:
    """Collect loaded AstrBot text/chat provider IDs without ever calling ``get_provider_by_id``."""
    base = _base_controller(controller)
    context = getattr(base, "context", None)
    expected_type = None
    try:
        from .bootstrap_provider import text_provider_predicate

        expected_type = text_provider_predicate(getattr(base, "native_types", None))
    except Exception:
        expected_type = None

    ids: set[str] = set()
    getter = getattr(context, "get_all_providers", None) if context is not None else None
    if callable(getter):
        try:
            providers = list(getter() or ())
        except Exception:
            providers = []
        for provider in providers:
            if not _is_text_provider(provider, expected_type):
                continue
            pid = _extract_provider_id(provider)
            if pid:
                ids.add(pid)
        return sorted(ids)

    active_session = session or getattr(base, "session", None) or getattr(base, "last_session", None)
    router = getattr(getattr(active_session, "application", None), "router", None)
    router_providers = getattr(router, "providers", None)
    if isinstance(router_providers, dict) or hasattr(router_providers, "items"):
        for pid, provider in router_providers.items():
            caps = getattr(provider, "capabilities", ()) or ()
            if not caps or "text" in caps:
                cleaned = str(pid or "").strip()
                if cleaned:
                    ids.add(cleaned)
    return sorted(ids)


def _split_provider_tokens(raw: str) -> tuple[list[str], bool]:
    """Return ``(tokens, is_multi_token)`` for a provider/fallback string."""
    stripped = raw.strip()
    if not stripped:
        return [], False
    if any(sep in stripped for sep in (",", "，", ";", "；", "\n", "\r")):
        tokens = [part.strip() for part in _MULTI_PROVIDER_SPLIT_RE.split(stripped) if part.strip()]
        return tokens, True
    return [stripped], False


def _replace_provider_tokens(raw: str, from_pid: str, to_pid: str) -> tuple[str, int]:
    tokens, is_multi = _split_provider_tokens(raw)
    if not tokens:
        return raw, 0
    if not is_multi:
        if tokens[0] == from_pid:
            return to_pid, 1
        return raw, 0
    replaced = 0
    updated: list[str] = []
    for token in tokens:
        if token == from_pid:
            replaced += 1
            if to_pid and to_pid not in updated:
                updated.append(to_pid)
        else:
            if token not in updated:
                updated.append(token)
    if not replaced:
        return raw, 0
    sep = "\n" if "\n" in raw else ","
    return sep.join(updated), replaced


def _parse_target_meta(target_json: str | None) -> dict[str, Any]:
    if not target_json:
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    try:
        doc = json.loads(target_json)
    except Exception:
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    if not isinstance(doc, dict):
        return {"layer": "unknown", "role_id": None, "bot_id": None, "scope": None}
    return {
        "layer": str(doc.get("layer") or "unknown"),
        "role_id": doc.get("role_id"),
        "bot_id": doc.get("bot_id"),
        "scope": doc.get("scope"),
    }


def _config_store(runtime: Any) -> Any:
    return getattr(runtime, "configuration_store", None) or runtime


def _is_model_provider_field(field_id: str) -> bool:
    return field_id.startswith("model.") and field_id.endswith((".provider", ".fallback"))


def _is_replacement_rules_field(field_id: str) -> bool:
    return field_id.startswith("model.") and field_id.endswith(".replacement_rules")


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    temporary = path.with_name(f".{path.name}-{uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_ext_dotted(data: dict[str, Any], dotted_key: str) -> tuple[str, str]:
    """Read a flat or nested extension config string; returns ``(value, storage_mode)``."""
    if dotted_key in data and isinstance(data.get(dotted_key), str):
        return str(data[dotted_key]).strip(), "flat"
    parts = dotted_key.split(".")
    cur: Any = data
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return "", "missing"
        cur = cur[part]
    if isinstance(cur, str):
        return cur.strip(), "nested"
    return "", "missing"


def _write_ext_dotted(data: dict[str, Any], dotted_key: str, value: str, *, mode: str = "auto") -> bool:
    """Update flat or nested extension config key in place. Returns True if mutated."""
    changed = False
    if dotted_key in data:
        if data.get(dotted_key) != value:
            data[dotted_key] = value
            changed = True
        if mode == "flat":
            return changed
    parts = dotted_key.split(".")
    if len(parts) == 1:
        if data.get(dotted_key) != value:
            data[dotted_key] = value
            return True
        return changed
    cur: Any = data
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            if changed:
                return True
            nxt = {}
            cur[part] = nxt
        cur = nxt
    leaf = parts[-1]
    if cur.get(leaf) != value:
        cur[leaf] = value
        changed = True
    return changed


def _extension_service(controller: Any, name: str) -> Any:
    base = _base_controller(controller)
    registry = getattr(base, "native_extensions", None)
    if registry is None:
        return None
    for method_name in ("service", "active_service", "api"):
        getter = getattr(registry, method_name, None)
        if callable(getter):
            try:
                svc = getter(name)
                if svc is not None:
                    return svc
            except Exception:
                continue
    return None


def _scan_configuration_values(runtime: Any, live_set: set[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    store = _config_store(runtime)
    if store is None or not callable(getattr(store, "read_all", None)):
        return items
    try:
        rows = store.read_all(
            """SELECT v.target_key, v.field_id, v.value_json, v.revision, t.target_json
               FROM configuration_values v
               LEFT JOIN configuration_targets t ON t.target_key = v.target_key""",
            (),
        )
    except Exception:
        logger.debug("[CompanionV2] 扫描 configuration_values 失败", exc_info=True)
        return items

    for row in rows:
        target_key = str(row["target_key"])
        field_id = str(row["field_id"])
        meta = _parse_target_meta(row["target_json"])
        try:
            value = json.loads(row["value_json"])
        except Exception:
            continue

        if _is_model_provider_field(field_id):
            if not isinstance(value, str) or not value.strip():
                continue
            tokens, _ = _split_provider_tokens(value)
            value_kind = "fallback" if field_id.endswith(".fallback") else "provider"
            for token in tokens:
                if token not in live_set:
                    items.append({
                        "scope": "model_tasks",
                        "location": "configuration_values",
                        "layer": meta["layer"],
                        "target_key": target_key,
                        "role_id": meta["role_id"],
                        "bot_id": meta["bot_id"],
                        "field_id": field_id,
                        "value_kind": value_kind,
                        "provider_id": token,
                        "reason": "provider_not_loaded",
                    })
        elif _is_replacement_rules_field(field_id):
            rules = value
            if isinstance(value, str):
                if not value.strip():
                    continue
                try:
                    rules = json.loads(value)
                except Exception:
                    continue
            if isinstance(rules, dict):
                rules = [rules]
            if not isinstance(rules, list):
                continue
            for idx, rule in enumerate(rules):
                if not isinstance(rule, dict):
                    continue
                rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                for key in RULE_PROVIDER_KEYS:
                    raw_pid = rule.get(key)
                    if isinstance(raw_pid, str) and raw_pid.strip() and raw_pid.strip() not in live_set:
                        items.append({
                            "scope": "replacement_rules",
                            "location": "configuration_values",
                            "layer": meta["layer"],
                            "target_key": target_key,
                            "role_id": meta["role_id"],
                            "bot_id": meta["bot_id"],
                            "field_id": field_id,
                            "rule_id": rule_id,
                            "rule_key": key,
                            "provider_id": raw_pid.strip(),
                            "reason": "provider_not_loaded",
                        })
        elif field_id in IMAGE_REVIEW_FIELDS:
            if not isinstance(value, str):
                continue
            cleaned = value.strip()
            if not cleaned:
                continue
            is_legacy_invalid = cleaned.lower() in LEGACY_INVALID_IMAGE_REVIEW_VALUES
            if is_legacy_invalid or cleaned not in live_set:
                items.append({
                    "scope": "image_review",
                    "location": "configuration_values",
                    "layer": meta["layer"],
                    "target_key": target_key,
                    "role_id": meta["role_id"],
                    "bot_id": meta["bot_id"],
                    "field_id": field_id,
                    "provider_id": cleaned,
                    "reason": "invalid_legacy_value" if is_legacy_invalid else "provider_not_loaded",
                })
    return items


def _scan_semantic_catalog(data_root: Path, live_set: set[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    db_path = data_root / "semantic-catalog.sqlite3"
    if not db_path.is_file():
        return items
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        apply_sidecar_pragmas(conn, enable_wal=False, read_only=True, busy_timeout_ms=5000)
        row = conn.execute("SELECT payload FROM settings WHERE id=1").fetchone()
        if row is None:
            return items
        payload = json.loads(row["payload"] or "{}")
        if not isinstance(payload, dict):
            return items
        for field in SEMANTIC_PROVIDER_FIELDS:
            raw = payload.get(field)
            if isinstance(raw, str) and raw.strip() and raw.strip() not in live_set:
                items.append({
                    "scope": "semantic_catalog",
                    "location": "semantic-catalog.sqlite3",
                    "layer": "global",
                    "field_id": field,
                    "provider_id": raw.strip(),
                    "reason": "provider_not_loaded",
                })
    except Exception:
        logger.debug("[CompanionV2] 扫描 semantic-catalog.sqlite3 失败", exc_info=True)
    finally:
        conn.close()
    return items


def _scan_global_defaults(controller: Any, live_set: set[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    base = _base_controller(controller)
    config = getattr(base, "config", None)
    if not isinstance(config, dict):
        return items
    model_cfg = config.get("model")
    if not isinstance(model_cfg, dict):
        return items
    for field in ("provider_id", "fallback_provider_id"):
        raw = model_cfg.get(field)
        if isinstance(raw, str) and raw.strip() and raw.strip() not in live_set:
            items.append({
                "scope": "global_defaults",
                "location": "plugin_config",
                "layer": "global",
                "field_id": f"model.{field}",
                "provider_id": raw.strip(),
                "reason": "provider_not_loaded",
            })
    raw_list = model_cfg.get("fallback_provider_ids")
    if isinstance(raw_list, list):
        for entry in raw_list:
            if isinstance(entry, str) and entry.strip() and entry.strip() not in live_set:
                items.append({
                    "scope": "global_defaults",
                    "location": "plugin_config",
                    "layer": "global",
                    "field_id": "model.fallback_provider_ids",
                    "provider_id": entry.strip(),
                    "reason": "provider_not_loaded",
                })
    elif isinstance(raw_list, str) and raw_list.strip():
        tokens, _ = _split_provider_tokens(raw_list)
        for token in tokens:
            if token not in live_set:
                items.append({
                    "scope": "global_defaults",
                    "location": "plugin_config",
                    "layer": "global",
                    "field_id": "model.fallback_provider_ids",
                    "provider_id": token,
                    "reason": "provider_not_loaded",
                })
    return items


_EXTENSION_PROVIDER_SPECS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("together", ("conversation.chat_provider_id", "conversation.vision_provider_id")),
    ("reality", ("vision_provider_id",)),
    ("game", ("draw_guess.vision_provider_id",)),
)


def _scan_extensions(controller: Any, data_root: Path, live_set: set[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    ext_root = data_root / "extensions"
    for ext_name, field_keys in _EXTENSION_PROVIDER_SPECS:
        cfg_path = ext_root / ext_name / "config.json"
        data: dict[str, Any] | None = None
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                logger.debug("[CompanionV2] 读取扩展配置失败 ext=%s", ext_name, exc_info=True)
        if data is not None:
            for dotted_key in field_keys:
                val, _mode = _read_ext_dotted(data, dotted_key)
                if val and val not in live_set:
                    items.append({
                        "scope": ext_name,
                        "location": f"extensions/{ext_name}/config.json",
                        "layer": "extension",
                        "field_id": f"{ext_name}.{dotted_key}",
                        "provider_id": val,
                        "reason": "provider_not_loaded",
                    })

    # Live together rooms / detached_rooms holding a stale model_provider_id
    together_svc = _extension_service(controller, "together")
    if together_svc is not None:
        seen_rooms: set[int] = set()
        for bucket_name in ("rooms", "detached_rooms"):
            bucket = getattr(together_svc, bucket_name, None)
            if not isinstance(bucket, dict):
                continue
            for room in bucket.values():
                if room is None or id(room) in seen_rooms:
                    continue
                seen_rooms.add(id(room))
                room_id = str(getattr(room, "room_id", "") or getattr(room, "id", "") or "")
                native_v2 = getattr(room, "native_v2", None)
                room_pid = str(getattr(native_v2, "model_provider_id", "") or "").strip() if native_v2 is not None else ""
                if not room_pid:
                    room_pid = str(getattr(room, "model_provider_id", "") or "").strip()
                if not room_pid:
                    execution = getattr(room, "execution", None)
                    if isinstance(execution, dict):
                        room_pid = str(execution.get("model_provider_id") or "").strip()
                if room_pid and room_pid not in live_set:
                    items.append({
                        "scope": "together",
                        "location": f"extensions/together/{bucket_name}",
                        "layer": "runtime",
                        "room_id": room_id,
                        "field_id": "together.room.model_provider_id",
                        "provider_id": room_pid,
                        "reason": "provider_not_loaded",
                    })
    return items


def _scan_astrbot_advisories(controller: Any, live_set: set[str]) -> list[dict[str, Any]]:
    """Read-only advisory check on AstrBot's main config (never mutates cmd_config.json)."""
    advisories: list[dict[str, Any]] = []
    base = _base_controller(controller)
    context = getattr(base, "context", None)
    getter = getattr(context, "get_config", None) if context is not None else None
    if not callable(getter):
        return advisories
    try:
        cfg = getter()
    except Exception:
        return advisories
    if not isinstance(cfg, dict):
        return advisories

    seen: set[tuple[str, str]] = set()

    def _add(path: str, pid: str) -> None:
        cleaned = pid.strip()
        if not cleaned or cleaned in live_set or (path, cleaned) in seen:
            return
        seen.add((path, cleaned))
        advisories.append({
            "path": path,
            "provider_id": cleaned,
            "read_only": True,
            "message": f"AstrBot 主配置 {path} 引用了未加载的 Provider「{cleaned}」，请在 AstrBot 仪表盘中手动更新。",
        })

    provider_settings = cfg.get("provider_settings")
    if isinstance(provider_settings, dict):
        caption_pid = provider_settings.get("default_image_caption_provider_id")
        if isinstance(caption_pid, str):
            _add("provider_settings.default_image_caption_provider_id", caption_pid)

    agent_runner = cfg.get("agent_runner")
    if isinstance(agent_runner, dict):
        runner_cfg = agent_runner.get("config")
        model_cfg = runner_cfg.get("model") if isinstance(runner_cfg, dict) else None
        fb = model_cfg.get("fallback_provider_ids") if isinstance(model_cfg, dict) else None
        if fb is None and isinstance(agent_runner.get("fallback_provider_ids"), (list, str)):
            fb = agent_runner.get("fallback_provider_ids")
            fb_path = "agent_runner.fallback_provider_ids"
        else:
            fb_path = "agent_runner.config.model.fallback_provider_ids"
        if isinstance(fb, list):
            for item in fb:
                if isinstance(item, str):
                    _add(fb_path, item)
        elif isinstance(fb, str) and fb.strip():
            tokens, _ = _split_provider_tokens(fb)
            for token in tokens:
                _add(fb_path, token)

    return advisories


def scan_stale_providers(controller: Any, runtime: Any, session: Any = None) -> dict[str, Any]:
    """Scan all 7 Companion V2 & AstrBot provider reference locations without side effects."""
    live = live_text_provider_ids(controller, session=session)
    live_set = set(live)
    data_root = Path(getattr(runtime, "data_root", getattr(_base_controller(controller), "data_root", Path.cwd()))).resolve()

    items: list[dict[str, Any]] = []
    items.extend(_scan_configuration_values(runtime, live_set))
    items.extend(_scan_semantic_catalog(data_root, live_set))
    items.extend(_scan_global_defaults(controller, live_set))
    items.extend(_scan_extensions(controller, data_root, live_set))
    advisories = _scan_astrbot_advisories(controller, live_set)

    by_provider: dict[str, list[dict[str, Any]]] = {}
    for entry in items:
        by_provider.setdefault(entry["provider_id"], []).append(entry)

    return {
        "live_providers": live,
        "stale_provider_ids": sorted(by_provider),
        "stale_count": len(items),
        "items": items,
        "by_provider": by_provider,
        "astrbot_advisories": advisories,
    }


def _normalize_scopes(scopes: Any) -> set[str]:
    if scopes is None:
        return {
            "model_tasks",
            "replacement_rules",
            "image_review",
            "semantic_catalog",
            "global_defaults",
            "together",
            "reality",
            "game",
        }
    if not isinstance(scopes, (list, tuple, set)):
        raise TaskError("stale_replace_invalid_scope", "scopes must be a list of scope identifiers")
    expanded: set[str] = set()
    for raw in scopes:
        if type(raw) is not str or not raw.strip():
            raise TaskError("stale_replace_invalid_scope", "scope identifier must be a non-empty string")
        name = raw.strip().lower()
        if name not in VALID_SCOPES:
            raise TaskError("stale_replace_invalid_scope", f"unsupported stale replacement scope: {name}")
        if name == "configuration":
            expanded.update({"model_tasks", "replacement_rules", "image_review"})
        elif name == "extensions":
            expanded.update({"together", "reality", "game"})
        else:
            expanded.add(name)
    if not expanded:
        raise TaskError("stale_replace_invalid_scope", "select at least one scope to replace")
    return expanded


def _replace_configuration_values(
    runtime: Any,
    *,
    from_pid: str,
    to_pid: str,
    active_scopes: set[str],
    now: datetime,
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    if not (active_scopes & {"model_tasks", "replacement_rules", "image_review"}):
        return details
    store = _config_store(runtime)
    if store is None or not callable(getattr(store, "transaction", None)):
        return details

    touched_targets: set[str] = set()
    with store.transaction() as conn:
        rows = conn.execute(
            """SELECT v.target_key, v.field_id, v.value_json, v.revision, t.target_json
               FROM configuration_values v
               LEFT JOIN configuration_targets t ON t.target_key = v.target_key"""
        ).fetchall()
        for row in rows:
            target_key = str(row["target_key"])
            field_id = str(row["field_id"])
            meta = _parse_target_meta(row["target_json"])
            try:
                value = json.loads(row["value_json"])
            except Exception:
                continue

            if "model_tasks" in active_scopes and _is_model_provider_field(field_id):
                if not isinstance(value, str) or not value.strip():
                    continue
                new_value, count = _replace_provider_tokens(value, from_pid, to_pid)
                if count:
                    conn.execute(
                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                        (canonical_encode(new_value), target_key, field_id),
                    )
                    touched_targets.add(target_key)
                    details.append({
                        "scope": "model_tasks",
                        "location": "configuration_values",
                        "layer": meta["layer"],
                        "target_key": target_key,
                        "role_id": meta["role_id"],
                        "field_id": field_id,
                        "from_provider_id": from_pid,
                        "to_provider_id": to_pid,
                    })
            elif "replacement_rules" in active_scopes and _is_replacement_rules_field(field_id):
                was_string = isinstance(value, str)
                rules = value
                if was_string:
                    if not value.strip():
                        continue
                    try:
                        rules = json.loads(value)
                    except Exception:
                        continue
                was_single_dict = isinstance(rules, dict)
                if was_single_dict:
                    rules = [rules]
                if not isinstance(rules, list):
                    continue
                mutated_rules = deepcopy(rules)
                rule_hits = 0
                for idx, rule in enumerate(mutated_rules):
                    if not isinstance(rule, dict):
                        continue
                    rule_id = str(rule.get("id") or rule.get("name") or f"rule-{idx + 1}")
                    for key in RULE_PROVIDER_KEYS:
                        raw_pid = rule.get(key)
                        if isinstance(raw_pid, str) and raw_pid.strip() == from_pid:
                            rule[key] = to_pid
                            if not to_pid:
                                rule["enabled"] = False
                            rule_hits += 1
                            details.append({
                                "scope": "replacement_rules",
                                "location": "configuration_values",
                                "layer": meta["layer"],
                                "target_key": target_key,
                                "role_id": meta["role_id"],
                                "field_id": field_id,
                                "rule_id": rule_id,
                                "rule_key": key,
                                "from_provider_id": from_pid,
                                "to_provider_id": to_pid,
                            })
                if rule_hits:
                    stored_obj: Any = mutated_rules[0] if was_single_dict else mutated_rules
                    stored_value = json.dumps(stored_obj, ensure_ascii=False) if was_string else stored_obj
                    conn.execute(
                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                        (canonical_encode(stored_value), target_key, field_id),
                    )
                    touched_targets.add(target_key)
            elif "image_review" in active_scopes and field_id in IMAGE_REVIEW_FIELDS:
                if isinstance(value, str) and value.strip() == from_pid:
                    conn.execute(
                        "UPDATE configuration_values SET value_json = ?, revision = revision + 1 WHERE target_key = ? AND field_id = ?",
                        (canonical_encode(to_pid), target_key, field_id),
                    )
                    touched_targets.add(target_key)
                    details.append({
                        "scope": "image_review",
                        "location": "configuration_values",
                        "layer": meta["layer"],
                        "target_key": target_key,
                        "role_id": meta["role_id"],
                        "field_id": field_id,
                        "from_provider_id": from_pid,
                        "to_provider_id": to_pid,
                    })

        if touched_targets:
            ts = encode_timestamp(now)
            for target_key in touched_targets:
                conn.execute(
                    "UPDATE configuration_targets SET revision = revision + 1, updated_at = ? WHERE target_key = ?",
                    (ts, target_key),
                )
    return details


def _replace_semantic_catalog(data_root: Path, *, from_pid: str, to_pid: str) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    db_path = data_root / "semantic-catalog.sqlite3"
    if not db_path.is_file():
        return details
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    try:
        conn.row_factory = sqlite3.Row
        apply_sidecar_pragmas(conn, enable_wal=False, read_only=False, busy_timeout_ms=5000)
        with conn:
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(settings)")}
            has_explicit = "explicit" in columns
            row = conn.execute(
                "SELECT revision, payload" + (", explicit" if has_explicit else "") + " FROM settings WHERE id=1"
            ).fetchone()
            if row is None:
                return details
            payload = json.loads(row["payload"] or "{}")
            if not isinstance(payload, dict):
                return details
            explicit_set: set[str] = set()
            if has_explicit:
                try:
                    raw_exp = json.loads(row["explicit"] or "[]")
                    if isinstance(raw_exp, list):
                        explicit_set = {str(x) for x in raw_exp if isinstance(x, str)}
                except Exception:
                    explicit_set = set()
            changed = False
            for field in SEMANTIC_PROVIDER_FIELDS:
                raw = payload.get(field)
                if isinstance(raw, str) and raw.strip() == from_pid:
                    payload[field] = to_pid
                    explicit_set.add(field)
                    changed = True
                    details.append({
                        "scope": "semantic_catalog",
                        "location": "semantic-catalog.sqlite3",
                        "layer": "global",
                        "field_id": field,
                        "from_provider_id": from_pid,
                        "to_provider_id": to_pid,
                    })
            if changed:
                if has_explicit:
                    conn.execute(
                        "UPDATE settings SET revision = revision + 1, payload = ?, explicit = ? WHERE id = 1",
                        (canonical_encode(payload), canonical_encode(sorted(explicit_set))),
                    )
                else:
                    conn.execute(
                        "UPDATE settings SET revision = revision + 1, payload = ? WHERE id = 1",
                        (canonical_encode(payload),),
                    )
    finally:
        conn.close()
    return details


def _replace_global_defaults(controller: Any, *, from_pid: str, to_pid: str) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    base = _base_controller(controller)
    config = getattr(base, "config", None)
    if not isinstance(config, dict):
        return details
    model_cfg = config.get("model")
    if not isinstance(model_cfg, dict):
        return details

    candidate = deepcopy(dict(config))
    cand_model = candidate.get("model")
    if not isinstance(cand_model, dict):
        return details

    changed = False
    for field in ("provider_id", "fallback_provider_id"):
        raw = cand_model.get(field)
        if isinstance(raw, str) and raw.strip() == from_pid:
            cand_model[field] = to_pid
            changed = True
            details.append({
                "scope": "global_defaults",
                "location": "plugin_config",
                "layer": "global",
                "field_id": f"model.{field}",
                "from_provider_id": from_pid,
                "to_provider_id": to_pid,
            })

    # Avoid duplicating primary == fallback after replacement
    if cand_model.get("provider_id") and cand_model.get("fallback_provider_id") == cand_model.get("provider_id"):
        cand_model["fallback_provider_id"] = ""

    raw_list = cand_model.get("fallback_provider_ids")
    if isinstance(raw_list, list):
        updated_list: list[Any] = []
        list_hits = 0
        for item in raw_list:
            if isinstance(item, str) and item.strip() == from_pid:
                list_hits += 1
                if to_pid and to_pid not in updated_list:
                    updated_list.append(to_pid)
            else:
                if item not in updated_list:
                    updated_list.append(item)
        if list_hits:
            cand_model["fallback_provider_ids"] = updated_list
            changed = True
            details.append({
                "scope": "global_defaults",
                "location": "plugin_config",
                "layer": "global",
                "field_id": "model.fallback_provider_ids",
                "from_provider_id": from_pid,
                "to_provider_id": to_pid,
            })
    elif isinstance(raw_list, str) and raw_list.strip():
        new_str, list_hits = _replace_provider_tokens(raw_list, from_pid, to_pid)
        if list_hits:
            cand_model["fallback_provider_ids"] = new_str
            changed = True
            details.append({
                "scope": "global_defaults",
                "location": "plugin_config",
                "layer": "global",
                "field_id": "model.fallback_provider_ids",
                "from_provider_id": from_pid,
                "to_provider_id": to_pid,
            })

    if changed:
        save = getattr(base, "save_plugin_config", None)
        if callable(save):
            save(candidate)
        else:
            config.clear()
            config.update(candidate)
        refresh = getattr(base, "refresh_settings", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                logger.debug("[CompanionV2] 替换全局默认模型后刷新 settings 跳过", exc_info=True)
    return details


def _replace_extensions(
    controller: Any,
    data_root: Path,
    *,
    from_pid: str,
    to_pid: str,
    active_scopes: set[str],
) -> list[dict[str, Any]]:
    details: list[dict[str, Any]] = []
    ext_root = data_root / "extensions"

    for ext_name, field_keys in _EXTENSION_PROVIDER_SPECS:
        if ext_name not in active_scopes:
            continue
        cfg_path = ext_root / ext_name / "config.json"
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            except Exception:
                loaded = None
            if isinstance(loaded, dict):
                mutated = deepcopy(loaded)
                file_changed = False
                for dotted_key in field_keys:
                    cur_val, mode = _read_ext_dotted(mutated, dotted_key)
                    if cur_val == from_pid:
                        if _write_ext_dotted(mutated, dotted_key, to_pid, mode=mode):
                            file_changed = True
                            details.append({
                                "scope": ext_name,
                                "location": f"extensions/{ext_name}/config.json",
                                "layer": "extension",
                                "field_id": f"{ext_name}.{dotted_key}",
                                "from_provider_id": from_pid,
                                "to_provider_id": to_pid,
                            })
                if file_changed:
                    _atomic_write_json(cfg_path, mutated)
                    svc = _extension_service(controller, ext_name)
                    if svc is not None:
                        svc_cfg = getattr(svc, "config", None)
                        if isinstance(svc_cfg, dict):
                            for dotted_key in field_keys:
                                cur_val, mode = _read_ext_dotted(svc_cfg, dotted_key)
                                if cur_val == from_pid:
                                    _write_ext_dotted(svc_cfg, dotted_key, to_pid, mode=mode)
                        if ext_name == "together":
                            if getattr(svc, "chat_provider_id", None) == from_pid:
                                setattr(svc, "chat_provider_id", to_pid)
                            if getattr(svc, "vision_provider_id", None) == from_pid:
                                setattr(svc, "vision_provider_id", to_pid)
                        elif ext_name == "reality":
                            if getattr(svc, "plugin_vision_provider_id", None) == from_pid:
                                setattr(svc, "plugin_vision_provider_id", to_pid)
                        elif ext_name == "game":
                            if getattr(svc, "draw_guess_vision_provider_id", None) == from_pid:
                                setattr(svc, "draw_guess_vision_provider_id", to_pid)

    if "together" in active_scopes:
        together_svc = _extension_service(controller, "together")
        if together_svc is not None:
            seen_rooms: set[int] = set()
            for bucket_name in ("rooms", "detached_rooms"):
                bucket = getattr(together_svc, bucket_name, None)
                if not isinstance(bucket, dict):
                    continue
                for room in bucket.values():
                    if room is None or id(room) in seen_rooms:
                        continue
                    seen_rooms.add(id(room))
                    room_changed = False
                    room_id = str(getattr(room, "room_id", "") or getattr(room, "id", "") or "")
                    native_v2 = getattr(room, "native_v2", None)
                    if native_v2 is not None and str(getattr(native_v2, "model_provider_id", "") or "").strip() == from_pid:
                        setattr(native_v2, "model_provider_id", to_pid)
                        room_changed = True
                    if str(getattr(room, "model_provider_id", "") or "").strip() == from_pid:
                        setattr(room, "model_provider_id", to_pid)
                        room_changed = True
                    execution = getattr(room, "execution", None)
                    if isinstance(execution, dict) and str(execution.get("model_provider_id") or "").strip() == from_pid:
                        execution["model_provider_id"] = to_pid
                        room_changed = True
                    if room_changed:
                        details.append({
                            "scope": "together",
                            "location": f"extensions/together/{bucket_name}",
                            "layer": "runtime",
                            "room_id": room_id,
                            "field_id": "together.room.model_provider_id",
                            "from_provider_id": from_pid,
                            "to_provider_id": to_pid,
                        })
    return details


def replace_stale_provider(
    controller: Any,
    runtime: Any,
    *,
    from_provider_id: str,
    to_provider_id: str,
    scopes: Any = None,
    session: Any = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically replace a stale provider ID across selected writable storage layers."""
    if type(from_provider_id) is not str or not from_provider_id.strip() or len(from_provider_id.strip()) > 256:
        raise TaskError("stale_replace_invalid", "from_provider_id must be a non-empty bounded string")
    if type(to_provider_id) is not str or len(to_provider_id.strip()) > 256:
        raise TaskError("stale_replace_invalid", "to_provider_id must be a bounded string")

    from_pid = from_provider_id.strip()
    to_pid = to_provider_id.strip()
    if from_pid == to_pid:
        raise TaskError("stale_replace_same_provider", "replacement target must differ from the stale provider")

    active_scopes = _normalize_scopes(scopes)
    live = live_text_provider_ids(controller, session=session)
    if to_pid and to_pid not in set(live):
        raise TaskError(
            "stale_replace_target_unavailable",
            f"目标 Provider「{to_pid}」当前未在 AstrBot 中加载，无法替换为该目标",
        )

    observed_at = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    data_root = Path(getattr(runtime, "data_root", getattr(_base_controller(controller), "data_root", Path.cwd()))).resolve()

    details: list[dict[str, Any]] = []
    details.extend(
        _replace_configuration_values(
            runtime,
            from_pid=from_pid,
            to_pid=to_pid,
            active_scopes=active_scopes,
            now=observed_at,
        )
    )
    if "semantic_catalog" in active_scopes:
        details.extend(_replace_semantic_catalog(data_root, from_pid=from_pid, to_pid=to_pid))
    if "global_defaults" in active_scopes:
        details.extend(_replace_global_defaults(controller, from_pid=from_pid, to_pid=to_pid))
    if active_scopes & {"together", "reality", "game"}:
        details.extend(
            _replace_extensions(
                controller,
                data_root,
                from_pid=from_pid,
                to_pid=to_pid,
                active_scopes=active_scopes,
            )
        )

    post_scan = scan_stale_providers(controller, runtime, session=session)
    return {
        "from_provider_id": from_pid,
        "to_provider_id": to_pid,
        "replaced_count": len(details),
        "details": details,
        "remaining_stale": post_scan["items"],
        "remaining_stale_provider_ids": post_scan["stale_provider_ids"],
        "astrbot_advisories": post_scan["astrbot_advisories"],
        "live_providers": post_scan["live_providers"],
    }
