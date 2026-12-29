"""Local diffusion backend probing, ComfyUI workflow import, and VRAM management.

Provides safe, bounded, single-request diagnostics for ComfyUI and SD WebUI /
Forge with actionable Chinese troubleshooting advice, per-node missing-node
detection (never fetching the full multi-MB /object_info dump), and raw
ComfyUI API JSON workflow import for visual node mapping.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
from time import monotonic
from typing import Any, Mapping
from urllib.parse import urlsplit

import aiohttp

from companion_v2.references.prompt_adapter import (
    MODEL_FAMILY_PRESETS,
    WEBUI_PRESET_ORDER,
    detect_model_family,
)
from .comfyui_service import redact_comfy_text
from .comfyui_templates import list_builtin_templates
from .comfyui_workflows import (
    WorkflowError,
    api_workflow,
    append_prompt_warnings,
    describe_workflow_nodes,
    infer_mapping,
    normalize_workflow_route,
)
_PROBE_LIST_LIMIT = 120
_PROBE_RESPONSE_MAX_BYTES = 4 * 1024 * 1024
_PROBE_NODE_CONCURRENCY = 6
_PROBE_NODE_MAX_BYTES = 2 * 1024 * 1024
_BEARER_PREFIX_RE = re.compile(r"^(?:bearer\s+)+", re.IGNORECASE)
logger = logging.getLogger(__name__)


def validate_local_base_url(raw_url: str) -> str:
    """Validate and normalize a local HTTP(S) base URL without credentials."""
    cleaned = str(raw_url or "").strip().rstrip("/")
    if not cleaned:
        raise ValueError("请先填写本地服务 API 地址（例如 ComfyUI 默认 http://127.0.0.1:8188，SD WebUI 默认 http://127.0.0.1:7860）。")
    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise ValueError("API 地址格式无效，请确认以 http:// 或 https:// 开头。") from exc
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API 地址必须以 http:// 或 https:// 开头并包含主机名或 IP。")
    if parsed.username or parsed.password or parsed.fragment or parsed.query:
        raise ValueError("API 地址中请勿包含账号密码、查询参数或锚点；鉴权请使用下方 API Key 输入框。")
    return cleaned


def build_local_troubleshooting_advice(
    backend: str,
    *,
    status: int = 0,
    error_kind: str = "",
    missing_nodes: list[str] | None = None,
) -> list[str]:
    """Return concise, beginner-friendly Chinese troubleshooting steps."""
    advice: list[str] = []
    if backend == "comfyui":
        if error_kind == "invalid_url":
            advice.append("请填写完整的 ComfyUI 地址，常见默认值为 http://127.0.0.1:8188。")
        elif error_kind == "connection_refused":
            advice.append("请确认 ComfyUI 已启动且端口号一致（默认 8188）。")
            advice.append("若 AstrBot 与 ComfyUI 不在同一台机器或处于 Docker 容器内，请在 ComfyUI 启动参数中添加 --listen 0.0.0.0。")
        elif error_kind == "timeout":
            advice.append("连接 ComfyUI 超时：服务可能正在加载大模型，或防火墙拦截了该端口，请稍后重试。")
        elif status in {401, 403}:
            advice.append("鉴权被拒绝（HTTP 401/403）：请核对反向代理或 ComfyUI 认证的 API Key 是否正确。")
        elif status == 404:
            advice.append("服务返回 404：请确认地址指向 ComfyUI 根路径（如 http://127.0.0.1:8188），不要多填 /prompt 或 /api。")
        elif status >= 500:
            advice.append(f"ComfyUI 服务端返回异常（HTTP {status}）：请查看 ComfyUI 控制台窗口中的报错日志。")
        elif error_kind:
            advice.append("请检查网络连通性、端口与代理设置，确认浏览器能否直接打开该 ComfyUI 地址。")
        if missing_nodes:
            preview = "、".join(missing_nodes[:8])
            suffix = f" 等共 {len(missing_nodes)} 个节点" if len(missing_nodes) > 8 else ""
            advice.append(f"当前工作流缺少节点：{preview}{suffix}。请在 ComfyUI Manager 安装缺失节点并重启，或改用下方内置零依赖模板。")
    else:
        if error_kind == "invalid_url":
            advice.append("请填写完整的 SD WebUI / Forge 地址，常见默认值为 http://127.0.0.1:7860。")
        elif error_kind == "connection_refused":
            advice.append("请确认 SD WebUI / Forge 已启动且端口号一致（默认 7860）。")
            advice.append("若跨机或容器访问，请在启动参数（COMMANDLINE_ARGS）中添加 --listen。")
        elif error_kind == "timeout":
            advice.append("连接 SD WebUI 超时：可能正在切换底模或初始化插件，请等待加载完成后重试。")
        elif status == 404:
            advice.append("未检测到 /sdapi/v1/ 接口（HTTP 404）：请在 webui-user.bat 或 webui-user.sh 的 COMMANDLINE_ARGS 中添加 --api 后重启 WebUI。")
        elif status in {401, 403}:
            advice.append("鉴权被拒绝（HTTP 401/403）：请检查 --api-auth 凭据或代理 API Key 是否匹配。")
        elif status >= 500:
            advice.append(f"SD WebUI 返回服务端错误（HTTP {status}）：请查看 WebUI 控制台终端日志。")
        elif error_kind:
            advice.append("请确认 SD WebUI / Forge 已启用 --api 且浏览器能访问该地址。")
    return advice


def _classify_transport_error(exc: BaseException) -> str:
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return "timeout"
    if isinstance(exc, aiohttp.ClientConnectorError):
        return "connection_refused"
    text = str(exc).lower()
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "refused" in text or "connect" in text or "cannot connect" in text:
        return "connection_refused"
    return "transport_error"


def _normalize_probe_api_key(api_key: str) -> str:
    cleaned = str(api_key or "").lstrip()
    if cleaned:
        cleaned = _BEARER_PREFIX_RE.sub("", cleaned).strip()
    return cleaned


def _probe_secrets(api_key: str) -> tuple[str, ...]:
    raw = str(api_key or "").strip()
    cleaned = _normalize_probe_api_key(api_key)
    values = [item for item in (raw, cleaned) if item]
    return tuple(dict.fromkeys(values))


def _auth_headers(api_key: str) -> dict[str, str]:
    key = _normalize_probe_api_key(api_key)
    if not key:
        return {}
    return {"Authorization": f"Bearer {key}", "X-API-Key": key}


async def _fetch_json_bounded(
    session: aiohttp.ClientSession,
    url: str,
    headers: Mapping[str, str],
    *,
    max_bytes: int = _PROBE_RESPONSE_MAX_BYTES,
) -> tuple[int, Any]:
    async with session.get(url, headers=dict(headers)) as resp:
        status = int(resp.status)
        chunks: list[bytes] = []
        total = 0
        async for chunk in resp.content.iter_chunked(65536):
            total += len(chunk)
            if total > max_bytes:
                return status, None
            chunks.append(chunk)
        raw = b"".join(chunks)
        if not raw:
            return status, None
        try:
            return status, json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:
            return status, None


def _extract_combo_choices(node_def: Mapping[str, Any] | None, input_name: str) -> list[str]:
    if not isinstance(node_def, Mapping):
        return []
    inp = node_def.get("input")
    if not isinstance(inp, Mapping):
        return []
    for bucket in ("required", "optional"):
        fields = inp.get(bucket)
        if isinstance(fields, Mapping) and input_name in fields:
            spec = fields[input_name]
            if isinstance(spec, list) and spec:
                first = spec[0]
                if isinstance(first, list):
                    return [str(v) for v in first if isinstance(v, str)][:_PROBE_LIST_LIMIT]
    return []


async def _probe_comfy_node_defs(
    session: aiohttp.ClientSession,
    base_url: str,
    headers: Mapping[str, str],
    class_types: list[str],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Fetch per-node ``/object_info/{cls}`` concurrently with bounded size."""
    unique = list(dict.fromkeys(c for c in class_types if isinstance(c, str) and c.strip()))
    if not unique:
        return {}, []
    sem = asyncio.Semaphore(_PROBE_NODE_CONCURRENCY)
    defs: dict[str, dict[str, Any]] = {}
    missing: list[str] = []

    async def _one(cls_name: str) -> None:
        async with sem:
            from urllib.parse import quote
            url = f"{base_url}/object_info/{quote(cls_name, safe='')}"
            try:
                status, data = await _fetch_json_bounded(
                    session, url, headers, max_bytes=_PROBE_NODE_MAX_BYTES,
                )
            except Exception:
                return
            if status == 200 and isinstance(data, dict) and isinstance(data.get(cls_name), dict):
                defs[cls_name] = data[cls_name]
            elif status in {200, 404}:
                missing.append(cls_name)

    await asyncio.gather(*(_one(cls) for cls in unique))
    return defs, sorted(dict.fromkeys(missing))


def _workflow_classes_from_map(workflows: Mapping[str, Any] | None) -> dict[str, list[str]]:
    by_op: dict[str, list[str]] = {}
    if not isinstance(workflows, Mapping):
        return by_op
    for op in ("generate", "edit", "mask_edit"):
        raw = workflows.get(op)
        if not raw:
            continue
        graph = raw.get("workflow") if isinstance(raw, Mapping) and isinstance(raw.get("workflow"), Mapping) else raw
        if not isinstance(graph, Mapping):
            continue
        classes = [
            str(node.get("class_type")).strip()
            for node in graph.values()
            if isinstance(node, Mapping) and isinstance(node.get("class_type"), str) and node.get("class_type").strip()
        ]
        if classes:
            by_op[op] = list(dict.fromkeys(classes))
    return by_op


async def probe_comfyui(
    base_url: str,
    api_key: str = "",
    *,
    workflows: Mapping[str, Any] | None = None,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Probe a ComfyUI server for version, GPU VRAM, queue, models, samplers, and missing nodes."""
    started = monotonic()
    secrets = _probe_secrets(api_key)
    try:
        normalized_url = validate_local_base_url(base_url)
    except ValueError as exc:
        return {
            "ok": False,
            "backend": "comfyui",
            # Never echo the rejected input: it may carry userinfo, query or fragment secrets.
            "base_url": "",
            "elapsed_ms": round((monotonic() - started) * 1000),
            "error": str(exc),
            "advice": build_local_troubleshooting_advice("comfyui", error_kind="invalid_url"),
        }

    headers = _auth_headers(api_key)
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    probe_classes = ["CheckpointLoaderSimple", "UNETLoader", "KSampler", "LoadImageMask"]
    wf_classes_by_op = _workflow_classes_from_map(workflows)
    for op_classes in wf_classes_by_op.values():
        probe_classes.extend(op_classes)

    async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
        try:
            stats_status, stats_data = await _fetch_json_bounded(
                session, f"{normalized_url}/system_stats", headers,
            )
        except Exception as exc:
            kind = _classify_transport_error(exc)
            error_text = redact_comfy_text(f"连接失败：{type(exc).__name__}: {exc}", secrets, max_chars=240)
            logger.warning(
                "[CompanionV2] ComfyUI 本地探测失败 url=%s kind=%s error=%s",
                redact_comfy_text(normalized_url, secrets, max_chars=160),
                kind,
                error_text,
            )
            return {
                "ok": False,
                "backend": "comfyui",
                "base_url": normalized_url,
                "elapsed_ms": round((monotonic() - started) * 1000),
                "status": 0,
                "error": error_text,
                "advice": build_local_troubleshooting_advice("comfyui", error_kind=kind),
            }

        if stats_status != 200 or not isinstance(stats_data, Mapping):
            logger.warning(
                "[CompanionV2] ComfyUI 本地探测返回异常状态 url=%s status=%s",
                redact_comfy_text(normalized_url, secrets, max_chars=160),
                stats_status,
            )
            return {
                "ok": False,
                "backend": "comfyui",
                "base_url": normalized_url,
                "elapsed_ms": round((monotonic() - started) * 1000),
                "status": stats_status,
                "error": f"ComfyUI 接口返回异常状态（HTTP {stats_status}）",
                "advice": build_local_troubleshooting_advice("comfyui", status=stats_status),
            }

        async def _get_queue() -> tuple[int, Any]:
            try:
                return await _fetch_json_bounded(session, f"{normalized_url}/queue", headers)
            except Exception:
                return 0, None

        (queue_status, queue_data), (node_defs, missing_all) = await asyncio.gather(
            _get_queue(),
            _probe_comfy_node_defs(session, normalized_url, headers, probe_classes),
        )

    sys_info = stats_data.get("system") if isinstance(stats_data.get("system"), Mapping) else {}
    version = str(sys_info.get("comfyui_version") or "").strip()

    # Format devices with MB & usage percent for crisp VRAM bars.
    devices: list[dict[str, Any]] = []
    for dev in stats_data.get("devices") or []:
        if not isinstance(dev, Mapping):
            continue
        total_b = int(dev.get("vram_total") or 0)
        free_b = int(dev.get("vram_free") or 0)
        total_mb = round(total_b / (1024 * 1024)) if total_b > 0 else 0
        free_mb = round(free_b / (1024 * 1024)) if free_b >= 0 and total_b > 0 else 0
        used_mb = max(0, total_mb - free_mb) if total_mb > 0 else 0
        used_pct = round((used_mb / total_mb) * 100, 1) if total_mb > 0 else 0.0
        devices.append({
            "name": str(dev.get("name") or "GPU"),
            "type": str(dev.get("type") or ""),
            "vram_total_mb": total_mb,
            "vram_free_mb": free_mb,
            "vram_used_mb": used_mb,
            "vram_used_pct": used_pct,
        })

    queue_running = 0
    queue_pending = 0
    if queue_status == 200 and isinstance(queue_data, Mapping):
        if isinstance(queue_data.get("queue_running"), list):
            queue_running = len(queue_data["queue_running"])
        if isinstance(queue_data.get("queue_pending"), list):
            queue_pending = len(queue_data["queue_pending"])

    missing_set = set(missing_all)
    missing_by_op: dict[str, list[str]] = {}
    workflow_missing: list[str] = []
    for op, classes in wf_classes_by_op.items():
        op_missing = [cls for cls in classes if cls in missing_set]
        if op_missing:
            missing_by_op[op] = op_missing
            workflow_missing.extend(op_missing)
    workflow_missing = sorted(dict.fromkeys(workflow_missing))

    checkpoints = _extract_combo_choices(node_defs.get("CheckpointLoaderSimple"), "ckpt_name")
    unets = _extract_combo_choices(node_defs.get("UNETLoader"), "unet_name")
    samplers = _extract_combo_choices(node_defs.get("KSampler"), "sampler_name")
    schedulers = _extract_combo_choices(node_defs.get("KSampler"), "scheduler")
    has_native_mask = "LoadImageMask" in node_defs

    advice = build_local_troubleshooting_advice("comfyui", missing_nodes=workflow_missing)
    return {
        "ok": True,
        "backend": "comfyui",
        "base_url": normalized_url,
        "elapsed_ms": round((monotonic() - started) * 1000),
        "version": version,
        "devices": devices,
        "queue": {
            "running": queue_running,
            "pending": queue_pending,
        },
        "capabilities": {
            "checkpoints": checkpoints,
            "unets": unets,
            "samplers": samplers,
            "schedulers": schedulers,
            "has_native_mask": has_native_mask,
        },
        "missing_nodes": workflow_missing,
        "missing_nodes_by_op": missing_by_op,
        "advice": advice,
        "error": "",
    }


async def probe_sd_webui(
    base_url: str,
    api_key: str = "",
    *,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Probe an SD WebUI / Forge server for samplers, schedulers, checkpoints, upscalers, VRAM, and extensions."""
    started = monotonic()
    secrets = _probe_secrets(api_key)
    try:
        normalized_url = validate_local_base_url(base_url)
    except ValueError as exc:
        return {
            "ok": False,
            "backend": "sd_webui",
            # Never echo the rejected input: it may carry userinfo, query or fragment secrets.
            "base_url": "",
            "elapsed_ms": round((monotonic() - started) * 1000),
            "error": str(exc),
            "advice": build_local_troubleshooting_advice("sd_webui", error_kind="invalid_url"),
        }

    headers = _auth_headers(api_key)
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _safe_get(session: aiohttp.ClientSession, suffix: str) -> tuple[int, Any, BaseException | None]:
        try:
            status, payload = await _fetch_json_bounded(session, f"{normalized_url}{suffix}", headers)
            return status, payload, None
        except Exception as exc:
            return 0, None, exc

    async with aiohttp.ClientSession(timeout=timeout) as session:
        (
            samplers_res,
            schedulers_res,
            models_res,
            upscalers_res,
            memory_res,
            options_res,
            adetailer_res,
            controlnet_res,
        ) = await asyncio.gather(
            _safe_get(session, "/sdapi/v1/samplers"),
            _safe_get(session, "/sdapi/v1/schedulers"),
            _safe_get(session, "/sdapi/v1/sd-models"),
            _safe_get(session, "/sdapi/v1/upscalers"),
            _safe_get(session, "/sdapi/v1/memory"),
            _safe_get(session, "/sdapi/v1/options"),
            _safe_get(session, "/adetailer/v1/ad_model"),
            _safe_get(session, "/controlnet/version"),
        )

    s_status, s_data, s_exc = samplers_res
    if s_exc is not None:
        kind = _classify_transport_error(s_exc)
        error_text = redact_comfy_text(f"连接失败：{type(s_exc).__name__}: {s_exc}", secrets, max_chars=240)
        logger.warning(
            "[CompanionV2] SD WebUI 本地探测失败 url=%s kind=%s error=%s",
            redact_comfy_text(normalized_url, secrets, max_chars=160),
            kind,
            error_text,
        )
        return {
            "ok": False,
            "backend": "sd_webui",
            "base_url": normalized_url,
            "elapsed_ms": round((monotonic() - started) * 1000),
            "status": 0,
            "error": error_text,
            "advice": build_local_troubleshooting_advice("sd_webui", error_kind=kind),
        }
    if s_status != 200 or not isinstance(s_data, list):
        logger.warning(
            "[CompanionV2] SD WebUI 本地探测返回异常状态 url=%s status=%s",
            redact_comfy_text(normalized_url, secrets, max_chars=160),
            s_status,
        )
        return {
            "ok": False,
            "backend": "sd_webui",
            "base_url": normalized_url,
            "elapsed_ms": round((monotonic() - started) * 1000),
            "status": s_status,
            "error": f"SD WebUI 接口返回异常状态（HTTP {s_status}）",
            "advice": build_local_troubleshooting_advice("sd_webui", status=s_status),
        }

    samplers = [
        str(item["name"]).strip()
        for item in s_data
        if isinstance(item, Mapping) and isinstance(item.get("name"), str) and item["name"].strip()
    ][:_PROBE_LIST_LIMIT]

    schedulers: list[str] = []
    if schedulers_res[0] == 200 and isinstance(schedulers_res[1], list):
        for item in schedulers_res[1]:
            if isinstance(item, Mapping):
                label = str(item.get("label") or item.get("name") or "").strip()
                if label and label not in schedulers:
                    schedulers.append(label)
        schedulers = schedulers[:_PROBE_LIST_LIMIT]

    models: list[dict[str, str]] = []
    if models_res[0] == 200 and isinstance(models_res[1], list):
        for item in models_res[1][:_PROBE_LIST_LIMIT]:
            if isinstance(item, Mapping):
                title = str(item.get("title") or item.get("model_name") or "").strip()
                name = str(item.get("model_name") or title).strip()
                if title:
                    models.append({
                        "title": title,
                        "model_name": name,
                        "family_hint": detect_model_family(checkpoint=name or title),
                    })

    upscalers: list[str] = []
    if upscalers_res[0] == 200 and isinstance(upscalers_res[1], list):
        upscalers = [
            str(item["name"]).strip()
            for item in upscalers_res[1]
            if isinstance(item, Mapping) and isinstance(item.get("name"), str) and item["name"].strip()
        ][:_PROBE_LIST_LIMIT]

    options = options_res[1] if options_res[0] == 200 and isinstance(options_res[1], Mapping) else {}
    active_model = str(options.get("sd_model_checkpoint") or "").strip()
    active_model_family = detect_model_family(checkpoint=active_model) if active_model else "auto"

    # Forge exposes forge_preset / forge_additional_modules / forge_unet_storage_dtype in options.
    is_forge = any(str(k).startswith("forge_") for k in options.keys()) or any(
        "flux" in str(m.get("model_name", "")).lower() for m in models
    )
    flavor = "forge" if is_forge else "a1111"

    devices: list[dict[str, Any]] = []
    mem_data = memory_res[1] if memory_res[0] == 200 and isinstance(memory_res[1], Mapping) else {}
    cuda_mem = mem_data.get("cuda") if isinstance(mem_data.get("cuda"), Mapping) else {}
    cuda_sys = cuda_mem.get("system") if isinstance(cuda_mem.get("system"), Mapping) else {}
    if isinstance(cuda_sys.get("total"), (int, float)) and cuda_sys["total"] > 0:
        total_mb = round(float(cuda_sys["total"]) / (1024 * 1024))
        free_mb = round(max(0.0, float(cuda_sys.get("free", 0))) / (1024 * 1024))
        used_mb = max(0, total_mb - free_mb)
        devices.append({
            "name": "CUDA GPU",
            "type": "cuda",
            "vram_total_mb": total_mb,
            "vram_free_mb": free_mb,
            "vram_used_mb": used_mb,
            "vram_used_pct": round((used_mb / total_mb) * 100, 1) if total_mb else 0.0,
        })

    adetailer_models: list[str] = []
    has_adetailer = False
    if adetailer_res[0] == 200 and isinstance(adetailer_res[1], Mapping):
        raw_ad = adetailer_res[1].get("ad_model")
        if isinstance(raw_ad, list):
            has_adetailer = True
            adetailer_models = [str(m) for m in raw_ad if isinstance(m, str)][:40]

    has_controlnet = controlnet_res[0] == 200 and isinstance(controlnet_res[1], Mapping)

    return {
        "ok": True,
        "backend": "sd_webui",
        "base_url": normalized_url,
        "elapsed_ms": round((monotonic() - started) * 1000),
        "flavor": flavor,
        "active_model": active_model,
        "active_model_family": active_model_family,
        "devices": devices,
        "capabilities": {
            "models": models,
            "samplers": samplers,
            "schedulers": schedulers,
            "upscalers": upscalers,
            "adetailer_models": adetailer_models,
            "has_adetailer": has_adetailer,
            "has_controlnet": has_controlnet,
        },
        "advice": [],
        "error": "",
    }


def _detect_comfy_workflow_family(workflow: Mapping[str, Any]) -> str:
    """Infer the likely model family from ComfyUI workflow node classes & loader filenames."""
    return detect_model_family(workflow=workflow)


def _comfy_slot_warnings(operation: str, workflow: Mapping[str, Any], mapping: Mapping[str, Any]) -> list[str]:
    nodes = [v for v in workflow.values() if isinstance(v, Mapping)]
    fields = mapping.get("fields") if isinstance(mapping.get("fields"), Mapping) else {}
    field_vals = [v for v in fields.values() if isinstance(v, Mapping)]
    has_image = any(n.get("class_type") in {"LoadImage", "ETN_LoadImageBase64"} for n in nodes) or any(
        f.get("kind") == "image" for f in field_vals
    )
    has_mask = any(n.get("class_type") in {"ETN_LoadMaskBase64", "LoadImageMask"} for n in nodes) or any(
        f.get("kind") == "mask" for f in field_vals
    )
    out: list[str] = []
    if operation == "generate" and (has_image or has_mask):
        out.append("文生图槽位（generate）检测到图片或蒙版输入节点，与文生图互斥：含参考图的工作流请切到「改图」页签导入 edit / mask_edit。")
    elif operation == "edit":
        if not has_image:
            out.append("普通改图槽位（edit）未检测到图片输入节点（LoadImage / ETN_LoadImageBase64）：纯文生图工作流请导入文生图 generate 槽位。")
        if has_mask:
            out.append("普通改图槽位（edit）检测到蒙版输入节点：局部重绘工作流请导入下方的 mask_edit 槽位。")
    elif operation == "mask_edit" and (not has_image or not has_mask):
        out.append("蒙版局部改图槽位（mask_edit）需同时包含底图（LoadImage / ETN_LoadImageBase64）与蒙版输入（原生 LoadImageMask、LoadImage Alpha 通道或 ETN_LoadMaskBase64）。")
    return out


async def inspect_comfyui_workflow(
    raw_workflow: Any,
    *,
    operation: str = "generate",
    base_url: str = "",
    api_key: str = "",
    probe_nodes: bool = False,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Parse raw ComfyUI API JSON (or wrapped route) and produce visual node mapping metadata."""
    op = operation if operation in {"generate", "edit", "mask_edit"} else "generate"
    parsed = raw_workflow
    if isinstance(raw_workflow, str):
        try:
            parsed = json.loads(raw_workflow)
        except ValueError:
            return {
                "ok": False,
                "error": "JSON 解析失败：请检查是否完整复制或拖入了有效的 .json 文件。",
                "advice": ["请确认文件内容为合法 JSON 对象，未被截断。"],
            }

    if isinstance(parsed, Mapping) and isinstance(parsed.get("nodes"), list) and isinstance(parsed.get("links"), list):
        return {
            "ok": False,
            "error": "检测到 ComfyUI 网页画布格式（包含 nodes/links 数组），无法直接执行。",
            "advice": [
                "请在 ComfyUI 网页右上角设置中开启「Enable Dev mode Options」，然后点击菜单中的「Save (API Format)」或「Workflow → Export (API)」重新导出 JSON。",
            ],
        }

    try:
        if isinstance(parsed, Mapping) and set(parsed.keys()) == {"workflow", "mapping"}:
            workflow = api_workflow(parsed["workflow"])
            mapping = copy.deepcopy(dict(parsed["mapping"]))
            inferred = infer_mapping(workflow)
            warnings = list(inferred.get("warnings") or [])
        else:
            workflow = api_workflow(parsed)
            inferred = infer_mapping(workflow)
            mapping = {
                "fields": copy.deepcopy(inferred["fields"]),
                "output_node": inferred["output_node"],
            }
            warnings = list(inferred.get("warnings") or [])
    except WorkflowError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "advice": [
                "请确认导出的是 ComfyUI API 格式工作流（每个键为节点 ID，包含 class_type 与 inputs 字段）。",
            ],
        }

    # Try strict normalization if output node exists so returned route is save-ready.
    route: dict[str, Any] = {"workflow": workflow, "mapping": mapping}
    try:
        route = normalize_workflow_route(route)
    except WorkflowError as exc:
        if str(exc) not in warnings:
            warnings.append(str(exc))

    nodes = describe_workflow_nodes(route["workflow"])
    append_warnings = append_prompt_warnings(route["workflow"], route["mapping"])
    slot_warnings = _comfy_slot_warnings(op, route["workflow"], route["mapping"])
    detected_family = _detect_comfy_workflow_family(route["workflow"])

    missing_nodes: list[str] = []
    if probe_nodes and str(base_url or "").strip():
        try:
            normalized_url = validate_local_base_url(base_url)
            classes = [n["class_type"] for n in nodes if n.get("class_type")]
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_seconds)) as session:
                _, missing_nodes = await _probe_comfy_node_defs(
                    session, normalized_url, _auth_headers(api_key), classes,
                )
        except Exception:
            missing_nodes = []

    advice = build_local_troubleshooting_advice("comfyui", missing_nodes=missing_nodes) if missing_nodes else []
    return {
        "ok": True,
        "operation": op,
        "route": route,
        "nodes": nodes,
        "node_count": len(route["workflow"]),
        "model_family": detected_family,
        "warnings": warnings,
        "append_warnings": append_warnings,
        "slot_warnings": slot_warnings,
        "missing_nodes": missing_nodes,
        "advice": advice,
    }


async def free_local_backend_vram(
    backend: str,
    base_url: str,
    api_key: str = "",
    *,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """Trigger immediate safe VRAM release on ComfyUI (/free) or SD WebUI (/sdapi/v1/unload-checkpoint)."""
    if backend not in {"comfyui", "sd_webui"}:
        return {"ok": False, "backend": backend, "message": "仅支持 ComfyUI 或 SD WebUI 释放显存。", "advice": []}
    try:
        normalized_url = validate_local_base_url(base_url)
    except ValueError as exc:
        return {
            "ok": False,
            "backend": backend,
            "message": str(exc),
            "advice": build_local_troubleshooting_advice(backend, error_kind="invalid_url"),
        }

    secrets = (api_key,) if api_key else ()
    headers = _auth_headers(api_key)
    if backend == "comfyui":
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_seconds), trust_env=False) as session:
                async with session.post(
                    f"{normalized_url}/free",
                    headers=headers,
                    json={"unload_models": True, "free_memory": True},
                ) as resp:
                    ok = 200 <= resp.status < 300
                    status = int(resp.status)
        except Exception as exc:
            return {
                "ok": False,
                "backend": "comfyui",
                "message": redact_comfy_text(f"释放显存请求失败：{type(exc).__name__}: {exc}", secrets, max_chars=200),
                "advice": build_local_troubleshooting_advice("comfyui", error_kind=_classify_transport_error(exc)),
            }
        return {
            "ok": ok,
            "backend": "comfyui",
            "message": "已通知 ComfyUI 卸载模型并释放显存（POST /free）。" if ok else f"释放显存请求返回 HTTP {status}。",
            "advice": [] if ok else build_local_troubleshooting_advice("comfyui", status=status),
        }

    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout_seconds), trust_env=False) as session:
            async with session.post(f"{normalized_url}/sdapi/v1/unload-checkpoint", headers=headers, json={}) as resp:
                ok = 200 <= resp.status < 300
                status = int(resp.status)
    except Exception as exc:
        return {
            "ok": False,
            "backend": "sd_webui",
            "message": redact_comfy_text(f"释放显存请求失败：{type(exc).__name__}: {exc}", secrets, max_chars=200),
            "advice": build_local_troubleshooting_advice("sd_webui", error_kind=_classify_transport_error(exc)),
        }
    return {
        "ok": ok,
        "backend": "sd_webui",
        "message": "已通知 SD WebUI 卸载当前底模释放显存。" if ok else f"SD WebUI 卸载底模返回 HTTP {status}。",
        "advice": [] if ok else build_local_troubleshooting_advice("sd_webui", status=status),
    }


def local_templates_and_presets() -> dict[str, Any]:
    """Return built-in ComfyUI templates and 4-family SD WebUI / Forge presets."""
    return {
        "templates": list_builtin_templates(),
        "presets": [MODEL_FAMILY_PRESETS[key].to_public_dict() for key in WEBUI_PRESET_ORDER],
        "families": {key: preset.to_public_dict() for key, preset in MODEL_FAMILY_PRESETS.items()},
    }
