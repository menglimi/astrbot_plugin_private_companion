"""Execute compiled native plans without prompt rewriting or backend fallback."""
from __future__ import annotations

import base64
import json
from random import getrandbits
from typing import Callable

import aiohttp

from .comfyui_service import ComfyDownloadError, ComfyUIIdleUnloader, ComfyUIService
from .comfyui_workflows import append_prompt_warnings, fill_workflow, validate_mapping
from .image_operations import inspect_image
from .image_preparation_task import PreparationError


class NativeRejected(PreparationError):
    """A definitive pre-execution rejection, distinct from an uncertain POST."""


class NativeClient:
    def __init__(self, backend: str, config: dict, directory, *, idle_unloader: ComfyUIIdleUnloader | None = None):
        self.backend, self.config = backend, config
        self.comfy = ComfyUIService(config, directory, idle_unloader=idle_unloader) if backend == "comfyui" else None
        self.session = None
        self._pending_comfy_warnings: list[dict] = []

    def schedule_comfy_idle_unload(self) -> bool:
        return self.comfy.schedule_idle_unload() if self.comfy is not None else False

    def cancel_comfy_idle_unload(self) -> None:
        if self.comfy is not None:
            self.comfy.cancel_idle_unload()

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
        async with session.request(method, self.config["base_url"] + path, allow_redirects=False, **kwargs) as response:
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > limit:
                    raise PreparationError("backend_response_too_large")
            if response.status in {400, 401, 403, 404, 405, 413, 422}:
                raise NativeRejected("backend_rejected")
            if response.status >= 300:
                raise PreparationError("backend_response_error")
            try:
                return json.loads(raw)
            except (ValueError, UnicodeError) as exc:
                raise PreparationError("backend_response_invalid") from exc

    async def health(self) -> dict:
        if self.backend == "comfyui":
            value = await self.request("GET", "/system_stats")
            return {"backend": self.backend, "available": True,
                    "version": str(value.get("system", {}).get("comfyui_version", ""))[:80]}
        samplers = await self.request("GET", "/sdapi/v1/samplers")
        return {"backend": self.backend, "available": isinstance(samplers, list),
                "samplers": [str(v["name"])[:100] for v in samplers if isinstance(v, dict) and "name" in v]}

    async def prepare_comfy(self, plan: dict, prompt: dict, references: dict[str, bytes],
                            check: Callable[[], None], record_upload: Callable[[str], None]) -> dict:
        definitions = await self.request("GET", "/object_info")
        check()
        if not isinstance(definitions, dict) or any(node["class_type"] not in definitions for node in plan["workflow"].values()):
            raise PreparationError("workflow_nodes_missing")
        mapping = validate_mapping(plan["workflow"], plan["mapping"], definitions)
        fields = mapping["fields"]
        values = {"positive_prompt": prompt["positive"], **plan["parameters"]}
        if "negative_prompt" in fields:
            values["negative_prompt"] = prompt["negative"]
        seed_fields = [name for name, field in fields.items()
                       if field["kind"] == "number" and field["input_name"] in {"seed", "noise_seed"}]
        if seed_fields:
            configured = self.config.get("parameters", {})
            default_seed = configured.get(plan["operation"], {}).get("seed", configured.get("seed"))
            seed = values.pop("seed", default_seed)
            for name in seed_fields:
                if fields[name]["mode"] != "preserve":
                    values[name] = getrandbits(32) if seed in (None, -1) else seed
        for binding in plan["reference_bindings"]:
            check()
            raw = references[binding["input_id"]]
            field = fields[binding["slot"]]
            if plan["workflow"][field["node_id"]]["class_type"] in {"ETN_LoadImageBase64", "ETN_LoadMaskBase64"}:
                values[binding["slot"]] = base64.b64encode(raw).decode("ascii")
            else:
                mime = inspect_image(raw)["media_type"]
                form = aiohttp.FormData()
                form.add_field("image", raw, filename="reference." + mime.split("/")[1], content_type=mime)
                form.add_field("overwrite", "false")
                form.add_field("type", "input")
                uploaded = await self.request("POST", "/upload/image", data=form)
                if not isinstance(uploaded, dict) or not isinstance(uploaded.get("name"), str):
                    raise PreparationError("reference_upload_unconfirmed")
                values[binding["slot"]] = "/".join(v for v in (str(uploaded.get("subfolder", "")), uploaded["name"]) if v)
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
                if (isinstance(value, str) and value and any(term in lowered for term in ("text", "prompt", "string"))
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
        payload = {**plan["parameters"], "prompt": prompt["positive"], "negative_prompt": prompt["negative"],
                   "n_iter": 1, "save_images": False, "send_images": True}
        if plan["operation"] in {"edit", "mask_edit"}:
            source = next(binding["input_id"] for binding in plan["reference_bindings"]
                          if binding.get("role", "edit_source") == "edit_source")
            payload["init_images"] = [base64.b64encode(references[source]).decode("ascii")]
            if plan.get("edit_region"):
                region = plan["edit_region"]
                payload.update(mask=base64.b64encode(references[region['mask_input_id']]).decode('ascii'),
                               inpainting_mask_invert=0, mask_blur=0, inpaint_full_res=False)
        else:
            payload.pop("denoising_strength", None)
        from ..image_prompt_capture import write_submission
        write_submission("sd_webui", {"prompt": payload["prompt"], "negative_prompt": payload["negative_prompt"]},
                         parameters={key: payload[key] for key in
                                     ("width", "height", "steps", "cfg_scale", "seed", "sampler_name") if key in payload},
                         boundary="json_request_body")
        value = await self.request("POST", "/sdapi/v1/" + ("img2img" if plan["operation"] in {"edit", "mask_edit"} else "txt2img"),
                                   json=payload, limit=96 * 1024 * 1024,
                                   timeout=aiohttp.ClientTimeout(total=int(self.config.get("timeout_seconds", 300))))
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
            decoded = [base64.b64decode(raw.split(",", 1)[-1] if raw.startswith("data:") else raw, validate=True)
                       for raw in images]
        except (ValueError, TypeError, AttributeError) as exc:
            raise PreparationError("backend_response_invalid") from exc
        return decoded, {"backend": "sd_webui", "response_received": True,
                         "output_count": len(decoded), "seeds": info.get("all_seeds", []) if isinstance(info, dict) else []}
