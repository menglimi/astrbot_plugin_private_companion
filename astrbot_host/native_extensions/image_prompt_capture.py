"""Opt-in image prompt comparison captures with bounded, scope-local retention."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import threading

_LOCK = threading.RLock()
_ACTIVE = ContextVar("image_prompt_capture", default=None)
_ID = re.compile(r"^[0-9a-f]{24}$")
_SECRET_KEY = re.compile(r"api[_-]?key|authorization|password|secret|access[_-]?token|cookie", re.I)
_SECRET_TEXT = re.compile(r"Bearer\s+[^\s,;\"']+|\b(?:sk|pk|pst|key|token)[_-][A-Za-z0-9._-]{8,}", re.I)
_LOCAL_PATH = re.compile(r"(?:[A-Za-z]:\\|/(?:home|Users|tmp|var|mnt)/)[^\s,;\"']+", re.I)
_NAI_WEIGHT_RE = re.compile(r"(?<!\w)-?\d+(?:\.\d+)?::(?:(?!::)[^\r\n])+::")
_NAI_BACKENDS = frozenset({"nai", "nai_image", "novelai"})


def _find_nai_weights(text, *, limit=5):
    if not isinstance(text, str) or "::" not in text:
        return []
    found = []
    for match in _NAI_WEIGHT_RE.finditer(text):
        snippet = match.group(0).strip()
        if snippet and snippet not in found:
            found.append(snippet[:90])
            if len(found) >= limit:
                break
    return found


def _iter_prompt_texts(value, prefix=""):
    if isinstance(value, str):
        if value.strip():
            yield prefix or "prompt", value
    elif isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            yield from _iter_prompt_texts(item, path)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            path = f"{prefix}[{index}]" if prefix else f"[{index}]"
            yield from _iter_prompt_texts(item, path)


def _cross_backend_nai_warnings(backend, prompts, prompt_sources=None):
    backend_low = str(backend or "").strip().lower()
    if backend_low in _NAI_BACKENDS:
        return []
    target_label = backend_low or "non-nai"
    warnings = []
    seen_keys = set()
    if isinstance(prompt_sources, dict):
        for field in ("style_prompt", "text2img_fixed_prompt", "selfie_fixed_prompt", "edit_fixed_prompt"):
            samples = _find_nai_weights(prompt_sources.get(field))
            if not samples:
                continue
            dedupe = ("source", field)
            if dedupe in seen_keys:
                continue
            seen_keys.add(dedupe)
            warnings.append({
                "code": "nai_weight_syntax_on_non_nai_backend",
                "backend": target_label,
                "field": field,
                "samples": samples,
                "message": (
                    f"角色生图配置 {field} 中包含 NovelAI 权重语法（{', '.join(samples[:3])}），"
                    f"但实际目标后端为 {target_label}（非 NAI）；这些权重前缀会原样传入并影响出图效果。"
                ),
            })
    for path, text in _iter_prompt_texts(prompts):
        samples = _find_nai_weights(text)
        if not samples:
            continue
        dedupe = ("submission", path)
        if dedupe in seen_keys:
            continue
        seen_keys.add(dedupe)
        warnings.append({
            "code": "nai_weight_syntax_on_non_nai_backend",
            "backend": target_label,
            "field": path,
            "samples": samples,
            "message": (
                f"提交给 {target_label} 的提示词字段 {path} 检测到 NovelAI 权重语法（{', '.join(samples[:3])}）；"
                "请检查角色 style_prompt / text2img_fixed_prompt 或 ComfyUI 工作流内嵌文本。"
            ),
        })
    return warnings


def _clean(value):
    if isinstance(value, dict):
        return {str(key): "[redacted]" if _SECRET_KEY.search(str(key)) else _clean(item)
                for key, item in value.items() if str(key).lower() not in {"image", "images", "data", "base64", "file_id", "reference_path"}}
    if isinstance(value, (tuple, list)):
        return [_clean(item) for item in value]
    if isinstance(value, str):
        return _LOCAL_PATH.sub("[local-path-redacted]", _SECRET_TEXT.sub("[redacted]", value))
    return value


def _scope(value):
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def _root(data_root):
    return Path(data_root)


def _config(root):
    try:
        doc = json.loads((root / "prompt-debug.json").read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError, TypeError):
        return {"enabled": False, "scopes": {}}


RETENTION_LIMIT = 40


def _scope_hashes(scope, legacy_scopes=()):
    keys = []
    seen = set()
    for candidate in (scope, *(legacy_scopes or ())):
        if not candidate:
            continue
        hashed = _scope(candidate)
        if hashed not in seen:
            seen.add(hashed)
            keys.append(hashed)
    return tuple(keys)


def _enabled(root, scope, *, legacy_scopes=()):
    scopes = _config(root).get("scopes", {})
    if not isinstance(scopes, dict):
        return False
    return any(scopes.get(key, False) is True for key in _scope_hashes(scope, legacy_scopes))


def settings(data_root, scope, enabled=None, *, legacy_scopes=()):
    key = _scope(scope)
    if not scope:
        raise ValueError("image_capture_scope_required")
    root = _root(data_root)
    with _LOCK:
        if enabled is not None:
            if type(enabled) is not bool:
                raise ValueError("image_capture_enabled_invalid")
            config = _config(root)
            config["enabled"] = False
            scopes = config.get("scopes")
            if not isinstance(scopes, dict):
                scopes = config["scopes"] = {}
            scopes[key] = enabled
            for alias_key in _scope_hashes("", legacy_scopes):
                if alias_key != key:
                    scopes.pop(alias_key, None)
            root.mkdir(parents=True, exist_ok=True)
            temp = root / "prompt-debug.json.tmp"
            temp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(root / "prompt-debug.json")
        return {"enabled": _enabled(root, scope, legacy_scopes=legacy_scopes), "retention": RETENTION_LIMIT}


def _write(root, scope, call_id, update, *, fallback_scopes=()):
    if not _enabled(root, scope, legacy_scopes=fallback_scopes):
        return
    try:
        with _LOCK:
            directory = root / "prompt-debug"
            directory.mkdir(parents=True, exist_ok=True)
            owner = _scope(scope)
            identifier = hashlib.sha256((str(scope) + ":" + str(call_id)).encode()).hexdigest()[:24]
            path = directory / (identifier + ".json")
            record = {}
            if path.exists():
                try:
                    record = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    pass
            record.update({"schema": "image.prompt-capture.v1", "id": identifier,
                           "scope": owner, "invocation_id": str(call_id),
                           "captured_at": datetime.now(timezone.utc).isoformat()})
            update(record)
            record = _clean(record)
            record.pop("sha256", None)
            record["sha256"] = hashlib.sha256(json.dumps(record, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            temp = path.with_suffix(".json.tmp")
            temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(path)
            owned_files = []
            for candidate in directory.glob("*.json"):
                if not _ID.fullmatch(candidate.stem):
                    continue
                try:
                    doc = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(doc, dict) and doc.get("scope") == owner:
                        owned_files.append((str(doc.get("captured_at") or ""), candidate.stat().st_mtime_ns, candidate))
                except (OSError, ValueError, TypeError):
                    continue
            owned_files.sort(key=lambda entry: (entry[0], entry[1], entry[2].name), reverse=True)
            for _, _, old in owned_files[RETENTION_LIMIT:]:
                try:
                    old.unlink()
                except OSError:
                    continue
    except (OSError, ValueError, TypeError):
        return


@contextmanager
def capture_turn(data_root, scope, call_id, prompt, negative_prompt, operation, parameters, *,
                 fallback_scopes=(), prompt_sources=None):
    root = _root(data_root)
    if _enabled(root, scope, legacy_scopes=fallback_scopes):
        def update(record):
            record.update({"operation": operation, "model_prompt": prompt,
                           "negative_prompt": negative_prompt, "parameters": parameters})
            if isinstance(prompt_sources, dict) and prompt_sources:
                record["prompt_sources"] = dict(prompt_sources)
        _write(root, scope, call_id, update, fallback_scopes=fallback_scopes)
        token = _ACTIVE.set((root, scope, call_id, tuple(fallback_scopes or ())))
    else:
        token = _ACTIVE.set(None)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


def write_submission(backend, prompts, *, model="", parameters=None, reference_roles=(),
                     boundary="provider_request", warnings=None):
    active = _ACTIVE.get()
    if active is None:
        return
    root, scope, call_id, fallback_scopes = active
    def update(record):
        sub_warnings = []
        if warnings:
            for item in warnings:
                if isinstance(item, dict) and item.get("message"):
                    sub_warnings.append(dict(item))
                elif isinstance(item, str) and item.strip():
                    sub_warnings.append({"code": "prompt_diagnostic", "message": item.strip()})
        sub_warnings.extend(_cross_backend_nai_warnings(backend, prompts, record.get("prompt_sources")))
        submissions = record.setdefault("submissions", [])
        entry = {"backend": backend, "model": model, "boundary": boundary,
                 "prompts": prompts, "parameters": parameters or {},
                 "reference_roles": list(reference_roles),
                 "at": datetime.now(timezone.utc).isoformat()}
        if sub_warnings:
            entry["warnings"] = sub_warnings
            existing = record.setdefault("warnings", [])
            seen_messages = {item.get("message") for item in existing if isinstance(item, dict)}
            for item in sub_warnings:
                msg = item.get("message")
                if msg and msg not in seen_messages:
                    existing.append(item)
                    seen_messages.add(msg)
        submissions.append(entry)
    _write(root, scope, call_id, update, fallback_scopes=fallback_scopes)


def listing(data_root, scope, *, legacy_scopes=()):
    root = _root(data_root)
    owners = set(_scope_hashes(scope, legacy_scopes))
    items = []
    with _LOCK:
        for path in (root / "prompt-debug").glob("*.json"):
            if not _ID.fullmatch(path.stem):
                continue
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                if item.get("scope") not in owners:
                    continue
                posts = item.get("submissions", [])
                warnings = item.get("warnings") if isinstance(item.get("warnings"), list) else []
                items.append({"id": item["id"], "invocation_id": item.get("invocation_id"),
                              "captured_at": item.get("captured_at"), "operation": item.get("operation"),
                              "backend": posts[-1].get("backend", "") if posts else "assembled",
                              "submissions": len(posts),
                              "warning_count": len(warnings)})
            except (OSError, ValueError, TypeError, KeyError):
                continue
    items.sort(key=lambda item: item.get("captured_at") or "", reverse=True)
    return {**settings(data_root, scope, legacy_scopes=legacy_scopes), "items": items}


def clear(data_root, scope, *, legacy_scopes=()):
    root = _root(data_root) / "prompt-debug"
    owners = set(_scope_hashes(scope, legacy_scopes))
    removed = 0
    with _LOCK:
        for path in root.glob("*.json"):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                if item.get("scope") in owners:
                    path.unlink()
                    removed += 1
            except (OSError, ValueError, TypeError):
                continue
    return {"removed": removed}


def detail(data_root, scope, identifier, *, legacy_scopes=()):
    if not isinstance(identifier, str) or not _ID.fullmatch(identifier):
        raise ValueError("image_capture_missing")
    try:
        item = json.loads((_root(data_root) / "prompt-debug" / (identifier + ".json")).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError("image_capture_missing") from None
    if item.get("scope") not in set(_scope_hashes(scope, legacy_scopes)):
        raise ValueError("image_capture_missing")
    return item
