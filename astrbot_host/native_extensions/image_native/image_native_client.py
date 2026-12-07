"""Execute compiled native plans without prompt rewriting or backend fallback."""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
import io
import json
from random import getrandbits
import time
from typing import Any, Callable, Iterable, Mapping
from urllib.parse import quote

import aiohttp
from PIL import Image, ImageOps

from companion_v2.references.prompt_adapter import PromptAdapter

from .comfyui_service import (
    ComfyDownloadError,
    ComfyUIIdleUnloader,
    ComfyUIService,
    redact_comfy_text,
)
from .comfyui_workflows import append_prompt_warnings, fill_workflow, validate_mapping
from .image_operations import inspect_image
from .image_preparation_task import PreparationError


OBJECT_INFO_CACHE_TTL_SECONDS = 300.0
OBJECT_INFO_CACHE_MAX_ENTRIES = 512
OBJECT_INFO_PER_NODE_LIMIT_BYTES = 2 * 1024 * 1024
OBJECT_INFO_CONCURRENCY = 6
_ERROR_RESPONSE_PREVIEW_BYTES = 16 * 1024


class NativeRejected(PreparationError):
    """A definitive pre-execution rejection, distinct from an uncertain POST."""


class ObjectInfoCache:
    """Bounded TTL LRU cache for per-node ComfyUI ``/object_info/{class_type}`` entries."""

    def __init__(
        self,
        *,
        ttl_seconds: float = OBJECT_INFO_CACHE_TTL_SECONDS,
        max_entries: int = OBJECT_INFO_CACHE_MAX_ENTRIES,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self.max_entries = max(16, int(max_entries))
        self._monotonic = monotonic
        self._entries: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, class_type: str) -> dict[str, Any] | None:
        item = self._entries.get(class_type)
        if item is None:
            self.misses += 1
            return None
        expires_at, definition = item
        if self._monotonic() >= expires_at:
            self._entries.pop(class_type, None)
            self.misses += 1
            return None
        self._entries.move_to_end(class_type)
        self.hits += 1
        return definition

    def set(self, class_type: str, definition: Mapping[str, Any]) -> None:
        if not isinstance(definition, Mapping):
            return
        expires_at = self._monotonic() + self.ttl_seconds
        self._entries[class_type] = (expires_at, dict(definition))
        self._entries.move_to_end(class_type)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()
        self.hits = 0
        self.misses = 0

    def stats(self) -> dict[str, int]:
        return {"entries": len(self._entries), "hits": self.hits, "misses": self.misses}


def _extract_http_error_summary(raw: bytes, *, secrets: tuple[str, ...] = ()) -> tuple[str, dict[str, Any]]:
    """Extract a redacted, bounded diagnostic line and optional ComfyUI node_errors."""
    snippet = raw[:_ERROR_RESPONSE_PREVIEW_BYTES]
    node_errors: dict[str, Any] = {}
    try:
        payload = json.loads(snippet.decode("utf-8", "strict"))
    except (ValueError, UnicodeError):
        return redact_comfy_text(snippet.decode("utf-8", "replace"), secrets, max_chars=300), {}
    if not isinstance(payload, Mapping):
        return redact_comfy_text(snippet.decode("utf-8", "replace"), secrets, max_chars=300), {}

    parts: list[str] = []
    err = payload.get("error")
    if isinstance(err, Mapping):
        for key in ("type", "message", "details"):
            val = err.get(key)
            if isinstance(val, str) and val.strip():
                parts.append(val.strip())
    elif isinstance(err, str) and err.strip():
        parts.append(err.strip())

    raw_node_errors = payload.get("node_errors")
    if isinstance(raw_node_errors, Mapping) and raw_node_errors:
        node_summaries: list[str] = []
        for node_id, info in list(raw_node_errors.items())[:5]:
            if not isinstance(info, Mapping):
                continue
            cls_type = str(info.get("class_type") or "")
            errs = info.get("errors")
            first_msg = ""
            if isinstance(errs, list) and errs:
                first = errs[0]
                if isinstance(first, Mapping):
                    first_msg = str(first.get("details") or first.get("message") or first.get("type") or "")
            label = f"{cls_type}(#{node_id})" if cls_type else f"#{node_id}"
            summary = f"{label}: {first_msg}" if first_msg else label
            node_summaries.append(summary)
            node_errors[str(node_id)] = {
                "class_type": redact_comfy_text(cls_type, secrets, max_chars=80),
                "message": redact_comfy_text(first_msg, secrets, max_chars=160),
            }
        if node_summaries:
            parts.append("node_errors=" + "; ".join(node_summaries))

    for key in ("detail", "errors", "message"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())
        elif isinstance(val, list) and val:
            first = val[0]
            if isinstance(first, Mapping):
                msg = str(first.get("msg") or first.get("message") or "")
                loc = first.get("loc")
                if msg:
                    parts.append(f"{'.'.join(str(x) for x in loc)}: {msg}" if isinstance(loc, list) and loc else msg)
            elif isinstance(first, str) and first.strip():
                parts.append(first.strip())

    if not parts:
        parts.append(snippet.decode("utf-8", "replace"))
    return redact_comfy_text(" | ".join(parts), secrets, max_chars=300), node_errors


def _encode_comfy_native_mask_png(mask_bytes: bytes, *, source_bytes: bytes | None = None) -> bytes:
    """Convert grayscale edit mask (white=inpaint, black=keep) to ComfyUI RGBA PNG.

    ComfyUI's native ``LoadImage`` (output slot 1) and ``LoadImageMask``
    (``channel="alpha"``) compute ``mask = 1.0 - alpha / 255.0``.
    Therefore ``alpha = 255 - mask_l``:
    - If ``source_bytes`` is provided (single composite ``LoadImage`` node),
      RGB carries the original source image and A carries ``255 - mask_l``.
    - Otherwise (standalone ``LoadImageMask`` or separate ``LoadImage`` mask
      node), RGB carries ``mask_l`` (so ``red/green/blue`` channels and
      ``ImageToMask`` also match!) while A carries ``255 - mask_l``.
    """
    with Image.open(io.BytesIO(mask_bytes)) as mask_img:
        mask_l = mask_img.convert("L")
    alpha = ImageOps.invert(mask_l)
    if source_bytes is not None:
        with Image.open(io.BytesIO(source_bytes)) as src_img:
            rgb = src_img.convert("RGB")
        if rgb.size != mask_l.size:
            alpha = alpha.resize(rgb.size, Image.Resampling.NEAREST)
        rgba = Image.merge("RGBA", (*rgb.split(), alpha))
    else:
        rgba = Image.merge("RGBA", (mask_l, mask_l, mask_l, alpha))
    out = io.BytesIO()
    rgba.save(out, format="PNG")
    return out.getvalue()


class NativeClient:
    def __init__(
        self,
        backend: str,
        config: dict,
        directory,
        *,
        idle_unloader: ComfyUIIdleUnloader | None = None,
        object_info_cache: ObjectInfoCache | None = None,
    ):
        self.backend, self.config = backend, config
        self.comfy = ComfyUIService(config, directory, idle_unloader=idle_unloader) if backend == "comfyui" else None
        self.object_info_cache = object_info_cache if object_info_cache is not None else ObjectInfoCache()
        self.session = None
        self._pending_comfy_warnings: list[dict] = []

    def schedule_comfy_idle_unload(self) -> bool:
        return self.comfy.schedule_idle_unload() if self.comfy is not None else False

    def cancel_comfy_idle_unload(self) -> None:
        if self.comfy is not None:
            self.comfy.cancel_idle_unload()

    async def free_comfy_vram(self, *, timeout_seconds: float = 1.5) -> bool:
        if self.comfy is None:
            return False
        return await self.comfy.free_vram(timeout_seconds=timeout_seconds)

    async def unload_sd_checkpoint(self, *, timeout_seconds: float = 5.0) -> bool:
        """Ask SD WebUI / Forge to unload the active checkpoint from VRAM."""
        if self.backend != "sd_webui":
            return False
        try:
            session = await self._http()
            timeout = aiohttp.ClientTimeout(total=max(0.5, float(timeout_seconds)))
            async with session.post(
                self.config["base_url"] + "/sdapi/v1/unload-checkpoint",
                json={},
                allow_redirects=False,
                timeout=timeout,
            ) as response:
                raw = bytearray()
                async for chunk in response.content.iter_chunked(16384):
                    raw.extend(chunk)
                    if len(raw) > 64 * 1024:
                        break
                return 200 <= int(response.status) < 300
        except asyncio.CancelledError:
            raise
        except Exception:
            return False

    async def close(self):
        if self.comfy is not None:
            await self.comfy.close()
        if self.session is not None:
            await self.session.close()

    async def _http(self):
        if self.comfy is not None:
            return await self.comfy._http()
        if self.session is None:
            headers = {"Authorization": "Bearer " + self.config["api_key"]} if self.config.get("api_key") else {}
            self.session = aiohttp.ClientSession(headers=headers, trust_env=False,
                                                  timeout=aiohttp.ClientTimeout(total=30))
        return self.session

    async def request(self, method: str, path: str, *, limit: int = 8 * 1024 * 1024, **kwargs):
        session = await self._http()
        secrets = (str(self.config.get("api_key") or ""),)
        async with session.request(method, self.config["base_url"] + path, allow_redirects=False, **kwargs) as response:
            status = int(response.status)
            is_error = status >= 300
            read_limit = _ERROR_RESPONSE_PREVIEW_BYTES if is_error else limit
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > read_limit:
                    if is_error:
                        break
                    raise PreparationError("backend_response_too_large")
            if status in {400, 401, 403, 404, 405, 413, 422}:
                detail, node_errors = _extract_http_error_summary(bytes(raw), secrets=secrets)
                raise NativeRejected("backend_rejected", status=status, detail=detail, node_errors=node_errors)
            if status >= 300:
                detail, node_errors = _extract_http_error_summary(bytes(raw), secrets=secrets)
                raise PreparationError("backend_response_error", status=status, detail=detail, node_errors=node_errors)
            try:
                return json.loads(raw)
            except (ValueError, UnicodeError) as exc:
                raise PreparationError("backend_response_invalid") from exc

    async def health(self) -> dict:
        if self.backend == "comfyui":
            stats = await self.request("GET", "/system_stats")
            system = stats.get("system", {}) if isinstance(stats, Mapping) else {}
            return {
                "backend": self.backend,
                "available": True,
                "version": str(system.get("comfyui_version", ""))[:80],
                "devices": stats.get("devices", []) if isinstance(stats, Mapping) else [],
            }
        samplers = await self.request("GET", "/sdapi/v1/samplers")
        return {
            "backend": self.backend,
            "available": isinstance(samplers, list),
            "samplers": [str(v["name"])[:100] for v in samplers if isinstance(v, dict) and "name" in v],
        }

    async def fetch_comfy_object_info(
        self,
        class_types: Iterable[str],
        *,
        concurrency: int = OBJECT_INFO_CONCURRENCY,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        """Fetch only the required ComfyUI node definitions via ``/object_info/{cls}`` with TTL LRU cache."""
        unique = sorted({str(cls).strip() for cls in class_types if isinstance(cls, str) and cls.strip()})
        if not unique:
            return {}
        definitions: dict[str, Any] = {}
        missing_to_fetch: list[str] = []
        for cls_name in unique:
            if use_cache:
                cached = self.object_info_cache.get(cls_name)
                if cached is not None:
                    definitions[cls_name] = cached
                    continue
            missing_to_fetch.append(cls_name)

        if not missing_to_fetch:
            return definitions

        sem = asyncio.Semaphore(max(1, int(concurrency)))

        async def _fetch_one(cls_name: str) -> tuple[str, dict[str, Any] | None]:
            async with sem:
                path = "/object_info/" + quote(cls_name, safe="")
                try:
                    payload = await self.request(
                        "GET",
                        path,
                        limit=OBJECT_INFO_PER_NODE_LIMIT_BYTES,
                    )
                except NativeRejected as exc:
                    if exc.status == 404:
                        return cls_name, None
                    raise
                if not isinstance(payload, dict):
                    raise PreparationError("backend_response_invalid")
                entry = payload.get(cls_name)
                if isinstance(entry, dict):
                    return cls_name, entry
                return cls_name, None

        results = await asyncio.gather(*(_fetch_one(cls_name) for cls_name in missing_to_fetch))
        for cls_name, entry in results:
            if entry is not None:
                definitions[cls_name] = entry
                if use_cache:
                    self.object_info_cache.set(cls_name, entry)
        return definitions

    async def _upload_comfy_image(self, raw: bytes, *, filename_stem: str = "reference") -> str:
        mime = inspect_image(raw)["media_type"]
        form = aiohttp.FormData()
        form.add_field("image", raw, filename=f"{filename_stem}.{mime.split('/')[1]}", content_type=mime)
        form.add_field("overwrite", "false")
        form.add_field("type", "input")
        uploaded = await self.request("POST", "/upload/image", data=form)
        if not isinstance(uploaded, dict) or not isinstance(uploaded.get("name"), str):
            raise PreparationError("reference_upload_unconfirmed")
        return "/".join(v for v in (str(uploaded.get("subfolder", "")), uploaded["name"]) if v)

    async def prepare_comfy(
        self,
        plan: dict,
        prompt: dict,
        references: dict[str, bytes],
        check: Callable[[], None],
        record_upload: Callable[[str], None],
    ) -> dict:
        needed_classes = [node["class_type"] for node in plan["workflow"].values()]
        definitions = await self.fetch_comfy_object_info(needed_classes)
        check()
        missing_nodes = sorted({cls for cls in needed_classes if cls not in definitions})
        if not isinstance(definitions, dict) or missing_nodes:
            raise PreparationError(
                "workflow_nodes_missing",
                detail="缺少 ComfyUI 节点：" + ", ".join(missing_nodes[:12]),
            )
        mapping = validate_mapping(plan["workflow"], plan["mapping"], definitions)
        fields = mapping["fields"]

        # Adapt prompts & distribute across single or multi-slot encoders (SDXL / Flux / SD3).
        adapted = PromptAdapter.adapt_prompts(
            prompt.get("positive", ""),
            prompt.get("negative", ""),
            family=str(self.config.get("model_family") or "auto"),
            workflow=plan["workflow"],
            parameters=plan.get("parameters"),
            apply_quality_preset=bool(self.config.get("apply_quality_preset", False)),
        )
        values: dict[str, Any] = PromptAdapter.adapt_comfyui_prompt_slots(mapping, plan["workflow"], adapted)
        if "positive_prompt" in fields and "positive_prompt" not in values and fields["positive_prompt"]["mode"] != "preserve":
            values["positive_prompt"] = adapted.positive
        if "negative_prompt" in fields and "negative_prompt" not in values and fields["negative_prompt"]["mode"] != "preserve":
            values["negative_prompt"] = adapted.negative

        # Adapt numeric parameters (width, height, steps, cfg, guidance, denoise, batch_size)
        # and only fill slots that exist and are not marked preserve.
        adapted_params = PromptAdapter.adapt_parameters(
            plan.get("parameters", {}),
            backend="comfyui",
            family=adapted.family,
            workflow=plan["workflow"],
        )
        for param_key, param_val in adapted_params.items():
            if param_key in {"seed", "noise_seed"}:
                continue
            if param_key in fields and fields[param_key]["kind"] == "number" and fields[param_key]["mode"] != "preserve":
                values[param_key] = param_val
            else:
                # Also match mapped number slots by input_name (e.g. ``cfg_stage`` -> ``cfg``)
                for slot_name, spec in fields.items():
                    if (
                        spec["kind"] == "number"
                        and spec["input_name"] == param_key
                        and spec["mode"] != "preserve"
                        and slot_name not in values
                    ):
                        values[slot_name] = param_val

        seed_fields = [
            name for name, field in fields.items()
            if field["kind"] == "number" and field["input_name"] in {"seed", "noise_seed"}
        ]
        if seed_fields:
            configured = self.config.get("parameters", {})
            default_seed = configured.get(plan["operation"], {}).get("seed", configured.get("seed"))
            seed = adapted_params.get("seed", default_seed)
            for name in seed_fields:
                if fields[name]["mode"] != "preserve":
                    values[name] = getrandbits(32) if seed in (None, -1) else seed

        # Detect whether a single native LoadImage node carries BOTH source image and alpha mask.
        bindings = list(plan.get("reference_bindings", ()))
        composite_mask_nodes: dict[str, dict[str, Any]] = {}
        image_node_by_id: dict[str, dict[str, Any]] = {}
        for binding in bindings:
            spec = fields[binding["slot"]]
            node_id = spec["node_id"]
            cls_name = plan["workflow"][node_id]["class_type"]
            if cls_name == "LoadImage":
                if spec["kind"] == "image":
                    image_node_by_id[node_id] = binding
                elif spec["kind"] == "mask":
                    composite_mask_nodes[node_id] = binding

        uploaded_composite: dict[str, str] = {}
        for binding in bindings:
            check()
            raw = references[binding["input_id"]]
            field = fields[binding["slot"]]
            node_id = field["node_id"]
            cls_name = plan["workflow"][node_id]["class_type"]

            if cls_name in {"ETN_LoadImageBase64", "ETN_LoadMaskBase64"}:
                values[binding["slot"]] = base64.b64encode(raw).decode("ascii")
            elif node_id in image_node_by_id and node_id in composite_mask_nodes:
                if node_id not in uploaded_composite:
                    src_binding = image_node_by_id[node_id]
                    msk_binding = composite_mask_nodes[node_id]
                    composite_png = _encode_comfy_native_mask_png(
                        references[msk_binding["input_id"]],
                        source_bytes=references[src_binding["input_id"]],
                    )
                    uploaded_composite[node_id] = await self._upload_comfy_image(
                        composite_png, filename_stem="inpaint_composite"
                    )
                    record_upload(src_binding["input_id"])
                    record_upload(msk_binding["input_id"])
                values[binding["slot"]] = uploaded_composite[node_id]
            elif field["kind"] == "mask" and cls_name in {"LoadImageMask", "LoadImage"}:
                mask_png = _encode_comfy_native_mask_png(raw)
                values[binding["slot"]] = await self._upload_comfy_image(mask_png, filename_stem="mask")
                record_upload(binding["input_id"])
            else:
                values[binding["slot"]] = await self._upload_comfy_image(raw, filename_stem="reference")
                record_upload(binding["input_id"])
            check()

        self._pending_comfy_warnings = [
            item for item in append_prompt_warnings(plan["workflow"], mapping)
            if not item.get("is_negative")
        ]
        return fill_workflow(plan["workflow"], mapping, values)

    async def submit_comfy(self, workflow: dict, output_node: str) -> str:
        from ..image_prompt_capture import write_submission
        texts = {}
        for node_id, node in workflow.items():
            inputs = node.get("inputs", {}) if isinstance(node, dict) else {}
            for key, value in inputs.items():
                lowered = str(key).lower()
                if (isinstance(value, str) and value and any(term in lowered for term in ("text", "prompt", "string", "clip_l", "t5xxl"))
                        and not any(term in lowered for term in ("image", "mask", "file"))):
                    texts.setdefault(str(node_id), {})[str(key)] = value
        texts = {node: fields for node, fields in texts.items() if fields}
        comfy_warnings = list(self._pending_comfy_warnings)
        self._pending_comfy_warnings = []
        write_submission(
            "comfyui",
            {"workflow_text_inputs": texts},
            boundary="prompt_workflow",
            warnings=comfy_warnings or None,
        )
        self.cancel_comfy_idle_unload()
        result = await self.request("POST", "/prompt", json={"client_id": self.comfy.client_id, "prompt": workflow})
        task_id = result.get("prompt_id") if isinstance(result, dict) else None
        if not isinstance(task_id, str) or not 1 <= len(task_id) <= 256:
            raise PreparationError("submission_unconfirmed")
        self.comfy._tasks[task_id] = output_node
        return task_id

    async def poll_comfy(self, task_id: str, output_node: str) -> dict:
        self.comfy._tasks[task_id] = output_node
        result = await self.comfy.get_result(task_id)
        if isinstance(result, dict) and result.get("status") in {"completed", "failed"}:
            self.schedule_comfy_idle_unload()
        return result

    async def wait_comfy_ws(
        self,
        task_id: str,
        output_node: str,
        *,
        timeout_seconds: float,
        client_id: str | None = None,
        check_guard=None,
    ) -> dict | None:
        if self.comfy is None or self.config.get("use_websocket") is False:
            return None
        result = await self.comfy.wait_for_task_ws(
            task_id,
            output_node,
            timeout_seconds=timeout_seconds,
            client_id=client_id,
            check_guard=check_guard,
        )
        if isinstance(result, dict) and result.get("status") in {"completed", "failed"}:
            self.schedule_comfy_idle_unload()
        return result

    async def download_comfy(self, url: str) -> bytes:
        base_url = (
            self.comfy.base_url
            if self.comfy is not None
            else str(self.config.get("base_url") or "").strip().rstrip("/")
        )
        if not base_url or not url.startswith(base_url + "/view?"):
            raise PreparationError("output_unavailable")
        if self.comfy is None:
            raise PreparationError("output_unavailable")
        try:
            return await self.comfy._download_bytes(url)
        except ComfyDownloadError as exc:
            if exc.code == "output_size_limit":
                raise PreparationError("output_size_limit") from exc
            if exc.code == "output_redirect_blocked":
                raise PreparationError("output_redirect_blocked") from exc
            raise PreparationError("output_unavailable") from exc
        finally:
            self.schedule_comfy_idle_unload()

    async def cancel_comfy(self, task_id: str, output_node: str) -> dict:
        self.comfy._tasks[task_id] = output_node
        try:
            return await self.comfy.cancel(task_id)
        finally:
            self.schedule_comfy_idle_unload()

    async def generate_sd(self, plan: dict, prompt: dict, references: dict[str, bytes]) -> tuple[list[bytes], dict]:
        raw_params = dict(plan["parameters"])
        adetailer_enabled = bool(raw_params.pop("adetailer_enabled", False))
        adetailer_model = str(raw_params.pop("adetailer_model", "face_yolov8n.pt") or "face_yolov8n.pt")
        ip_adapter_enabled = bool(raw_params.pop("ip_adapter_enabled", False))
        ip_adapter_model = str(raw_params.pop("ip_adapter_model", "") or "")
        ip_adapter_weight = float(raw_params.pop("ip_adapter_weight", 0.7))

        # Keep inpaint controls separate so txt2img / non-mask img2img never send stray mask fields.
        inpaint_overrides = {
            key: raw_params.pop(key)
            for key in ("mask_blur", "inpaint_full_res", "inpaint_full_res_padding",
                        "inpainting_fill", "inpainting_mask_invert", "resize_mode")
            if key in raw_params
        }

        adapted = PromptAdapter.adapt_prompts(
            prompt.get("positive", ""),
            prompt.get("negative", ""),
            family=str(self.config.get("model_family") or "auto"),
            parameters=raw_params,
            apply_quality_preset=bool(self.config.get("apply_quality_preset", False)),
        )
        adapted_params = PromptAdapter.adapt_parameters(
            raw_params,
            backend="sd_webui",
            family=adapted.family,
        )

        payload: dict[str, Any] = {
            **adapted_params,
            "prompt": adapted.positive,
            "negative_prompt": adapted.negative,
            "n_iter": 1,
            "save_images": False,
            "send_images": True,
        }
        # Only forward Hires.fix sub-fields when enable_hr is True.
        if not payload.get("enable_hr"):
            for key in ("enable_hr", "hr_scale", "hr_upscaler", "hr_second_pass_steps", "hr_denoising_strength"):
                payload.pop(key, None)
        else:
            payload.setdefault("hr_scale", 1.5)
            payload.setdefault("hr_denoising_strength", 0.45)

        alwayson_scripts: dict[str, Any] = {}
        if adetailer_enabled:
            alwayson_scripts["ADetailer"] = {
                "args": [True, False, {"ad_model": adetailer_model}],
            }

        extra_ip_refs: list[bytes] = []
        if plan["operation"] in {"edit", "mask_edit"}:
            source_binding = next(
                (binding for binding in plan["reference_bindings"]
                 if binding.get("role", "edit_source") == "edit_source"),
                plan["reference_bindings"][0],
            )
            payload["init_images"] = [base64.b64encode(references[source_binding["input_id"]]).decode("ascii")]
            if ip_adapter_enabled:
                for binding in plan["reference_bindings"]:
                    if binding["input_id"] != source_binding["input_id"]:
                        extra_ip_refs.append(references[binding["input_id"]])
                if not extra_ip_refs:
                    extra_ip_refs.append(references[source_binding["input_id"]])
            if plan.get("edit_region"):
                region = plan["edit_region"]
                payload.update(
                    mask=base64.b64encode(references[region["mask_input_id"]]).decode("ascii"),
                    inpainting_mask_invert=inpaint_overrides.get("inpainting_mask_invert", 0),
                    mask_blur=inpaint_overrides.get("mask_blur", 4),
                    inpaint_full_res=inpaint_overrides.get("inpaint_full_res", True),
                    inpaint_full_res_padding=inpaint_overrides.get("inpaint_full_res_padding", 32),
                    inpainting_fill=inpaint_overrides.get("inpainting_fill", 1),
                    resize_mode=inpaint_overrides.get("resize_mode", 0),
                )
            elif "resize_mode" in inpaint_overrides:
                payload["resize_mode"] = inpaint_overrides["resize_mode"]
        else:
            payload.pop("denoising_strength", None)

        if ip_adapter_enabled and extra_ip_refs:
            cn_unit: dict[str, Any] = {
                "enabled": True,
                "module": "ip-adapter_clip_sdxl" if adapted.family in {"sdxl", "illustrious", "pony"} else "ip-adapter_clip_sd15",
                "weight": max(0.0, min(2.0, ip_adapter_weight)),
                "image": base64.b64encode(extra_ip_refs[0]).decode("ascii"),
            }
            if ip_adapter_model:
                cn_unit["model"] = ip_adapter_model
            alwayson_scripts["controlnet"] = {"args": [cn_unit]}

        if alwayson_scripts:
            payload["alwayson_scripts"] = alwayson_scripts

        from ..image_prompt_capture import write_submission
        write_submission(
            "sd_webui",
            {"prompt": payload["prompt"], "negative_prompt": payload["negative_prompt"]},
            parameters={
                key: payload[key] for key in (
                    "width", "height", "steps", "cfg_scale", "distilled_cfg_scale",
                    "seed", "sampler_name", "scheduler", "enable_hr", "mask_blur", "inpaint_full_res",
                ) if key in payload
            },
            boundary="json_request_body",
        )
        value = await self.request(
            "POST",
            "/sdapi/v1/" + ("img2img" if plan["operation"] in {"edit", "mask_edit"} else "txt2img"),
            json=payload,
            limit=96 * 1024 * 1024,
            timeout=aiohttp.ClientTimeout(total=int(self.config.get("timeout_seconds", 300))),
        )
        if not isinstance(value, dict) or not isinstance(value.get("images"), list):
            raise PreparationError("backend_response_invalid")
        info = value.get("info", {})
        try:
            info = json.loads(info) if isinstance(info, str) else info
        except ValueError:
            info = {}
        start = info.get("index_of_first_image", 0) if isinstance(info, dict) else 0
        if type(start) is not int or not 0 <= start < len(value["images"]):
            raise PreparationError("backend_response_invalid")
        images = value["images"][start:]
        if not 1 <= len(images) <= payload["batch_size"]:
            raise PreparationError("backend_response_invalid")
        try:
            decoded = [
                base64.b64decode(raw.split(",", 1)[-1] if raw.startswith("data:") else raw, validate=True)
                for raw in images
            ]
        except (ValueError, TypeError, AttributeError) as exc:
            raise PreparationError("backend_response_invalid") from exc
        return decoded, {
            "backend": "sd_webui",
            "response_received": True,
            "output_count": len(decoded),
            "seeds": info.get("all_seeds", []) if isinstance(info, dict) else [],
            "model_family": adapted.family,
        }
