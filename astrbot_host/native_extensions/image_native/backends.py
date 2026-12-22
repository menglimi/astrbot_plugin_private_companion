"""Pure transport reuse behind a new owner and independent V2 configuration."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from companion_v2.references.prompt_adapter import MODEL_FAMILY_SET, normalize_model_family

from .comfyui_service import ComfyUIIdleUnloader, redact_comfy_text
from .comfyui_workflows import (
    WorkflowError,
    ancestors,
    normalize_workflow_route,
)
from .image_native_client import NativeClient, NativeRejected, ObjectInfoCache
from .image_preparation_task import PreparationError
from .output_configuration import normalize_comfyui_idle_unload_seconds
from .owner import checked as _checked_guard
from .types import (BackendResult, ImageInvocation, NativeImageError, ReferenceImage,
                    aspect_ratio_dimensions, document, fingerprint, validate_masked_inputs)


_ERROR_CODE_RE = re.compile(r"[a-z][a-z0-9_]{0,95}")

_SD_ALLOWED_PARAMETERS = frozenset({
    "width", "height", "steps", "cfg_scale", "cfg", "guidance", "distilled_cfg_scale",
    "seed", "batch_size", "sampler_name", "scheduler", "denoising_strength", "denoise",
    "enable_hr", "hr_scale", "hr_upscaler", "hr_second_pass_steps", "hr_denoising_strength",
    "override_settings",
    "mask_blur", "inpaint_full_res", "inpaint_full_res_padding",
    "inpainting_fill", "inpainting_mask_invert", "resize_mode",
    "adetailer_enabled", "adetailer_model",
    "ip_adapter_enabled", "ip_adapter_model", "ip_adapter_weight",
})

_REFERENCE_ROLE_PRIORITY = {
    "edit_source": 0,
    "identity": 1,
    "co_character": 2,
    "outfit": 3,
    "pose": 4,
    "style": 5,
    "scene": 6,
    "background": 7,
    "continuity": 8,
}


class GuardedClient(NativeClient):
    def __init__(
        self,
        backend,
        config,
        directory,
        fence,
        *,
        idle_unloader: ComfyUIIdleUnloader | None = None,
        object_info_cache: ObjectInfoCache | None = None,
    ):
        # Native plans carry embedded graphs. The transport must not resolve the
        # old workflow-file catalog while connecting or recovering a task.
        super().__init__(
            backend,
            {**config, "workflows": []},
            directory,
            idle_unloader=idle_unloader,
            object_info_cache=object_info_cache,
        )
        self.fence = fence
        if self.comfy is not None:
            original_request = self.comfy._request

            async def guarded_request(method, path, **kwargs):
                await self._check(method, path)
                return await original_request(method, path, **kwargs)

            self.comfy._request = guarded_request

    async def _check(self, method, path=""):
        # Read checks and ComfyUI input-image staging (/upload/image) happen
        # before /prompt is submitted; they still enforce live authorization
        # without marking the operation as dispatched to remote generation.
        pre_submit = method == "GET" or (self.backend == "comfyui" and path == "/upload/image")
        check = getattr(self.fence, "read", self.fence) if pre_submit else self.fence
        await _checked_guard(check)

    async def request(self, method, path, **kwargs):
        await self._check(method, path)
        return await super().request(method, path, **kwargs)

    async def download_comfy(self, url):
        await self._check("GET", "/view")
        return await super().download_comfy(url)

    async def wait_comfy_ws(self, task_id: str, output_node: str, *, timeout_seconds: float, client_id: str | None = None, check_guard=None):
        async def _ws_guard():
            await self._check("GET", "/ws")
            if check_guard is not None:
                await check_guard()

        return await super().wait_comfy_ws(
            task_id,
            output_node,
            timeout_seconds=timeout_seconds,
            client_id=client_id,
            check_guard=_ws_guard,
        )


def _node_output_connected(workflow: dict, active: set[str], node_id: str, slot_index: int | None = None) -> bool:
    for active_id in active:
        node = workflow.get(active_id)
        if not isinstance(node, dict):
            continue
        for value in node.get("inputs", {}).values():
            if not isinstance(value, list) or len(value) < 2 or str(value[0]) != node_id:
                continue
            if slot_index is None or value[1] == slot_index:
                return True
    return False


class NativeTransportBackend:
    """The administrator supplies a V2 endpoint and optional embedded workflows.

    No legacy preparation service, routing, file reference catalog, persona
    settings, or old data directory is consulted.
    """

    def __init__(
        self,
        backend: str,
        config: dict,
        directory: Path,
        *,
        idle_unloader: ComfyUIIdleUnloader | None = None,
        object_info_cache: ObjectInfoCache | None = None,
        ws_results: dict[str, dict[str, Any]] | None = None,
    ):
        if backend not in {"sd_webui", "comfyui"}:
            raise NativeImageError("native_backend_unconfigured")
        if not isinstance(config, dict):
            raise NativeImageError("native_configuration_invalid")
        self.backend = backend
        self.config = json.loads(document(config))
        for name in ("parameters", "workflows"):
            value = self.config.get(name, {})
            try:
                value = json.loads(value) if isinstance(value, str) else value
            except ValueError as exc:
                raise NativeImageError("native_configuration_invalid") from exc
            if not isinstance(value, dict):
                raise NativeImageError("native_configuration_invalid")
            self.config[name] = value
        parameter_config = self.config["parameters"]
        operation_parameters = {name: parameter_config.get(name, {}) for name in ("generate", "edit", "mask_edit")}
        shared_parameters = {key: value for key, value in parameter_config.items()
                             if key not in operation_parameters}
        if any(not isinstance(value, dict) for value in operation_parameters.values()):
            raise NativeImageError("native_configuration_invalid")
        for operation, specific in operation_parameters.items():
            ImageInvocation("configuration", "configuration", "configuration", "configuration", operation,
                            "configuration", parameters={**shared_parameters, **specific})
        if (not isinstance(self.config.get("api_key", ""), str)
                or type(self.config.get("timeout_seconds", 300)) is not int
                or self.config.get("timeout_seconds", 300) < 1):
            raise NativeImageError("native_configuration_invalid")
        if "model_family" in self.config:
            raw_family = self.config["model_family"]
            if not isinstance(raw_family, str) or normalize_model_family(raw_family, default="") not in MODEL_FAMILY_SET:
                raise NativeImageError("native_configuration_invalid")
            self.config["model_family"] = normalize_model_family(raw_family, default="auto")
        if "apply_quality_preset" in self.config and type(self.config["apply_quality_preset"]) is not bool:
            raise NativeImageError("native_configuration_invalid")
        if backend == "comfyui":
            if "idle_unload_seconds" in self.config:
                try:
                    self.config["idle_unload_seconds"] = normalize_comfyui_idle_unload_seconds(
                        self.config.get("idle_unload_seconds"), strict=True,
                    )
                except NativeImageError as exc:
                    raise NativeImageError("native_configuration_invalid") from exc
            for flag in ("auto_free_on_oom", "use_websocket"):
                if flag in self.config and type(self.config[flag]) is not bool:
                    raise NativeImageError("native_configuration_invalid")

        if backend == "sd_webui":
            self.operations = ("generate", "edit", "mask_edit")
        else:
            operations = []
            for operation in ("generate", "edit", "mask_edit"):
                raw_route = self.config["workflows"].get(operation)
                if not raw_route:
                    continue
                route = self._resolve_route(raw_route, strict=False)
                if route is None:
                    continue
                if operation == "mask_edit":
                    try:
                        self._validate_mask_workflow(route)
                    except (NativeImageError, AttributeError, KeyError, TypeError):
                        continue
                operations.append(operation)
            self.operations = tuple(operations)
        if not self.operations:
            raise NativeImageError("native_workflow_unconfigured")
        raw = str(self.config.get("base_url", "")).strip().rstrip("/")
        parsed = urlsplit(raw)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment):
            raise NativeImageError("native_endpoint_invalid")
        self.config["base_url"] = raw
        self.directory = Path(directory)
        recovery_config = self.config.copy()
        if backend == "comfyui":
            # Runtime-only scheduling/transport preferences do not change which
            # server owns a saved task.
            recovery_config.pop("idle_unload_seconds", None)
            recovery_config.pop("auto_free_on_oom", None)
            recovery_config.pop("use_websocket", None)
        self.revision = fingerprint({"backend": backend, "config": recovery_config})
        self._closed = False
        self._object_info_cache = object_info_cache if object_info_cache is not None else ObjectInfoCache()
        self._ws_results = ws_results if ws_results is not None else {}
        if backend == "comfyui":
            if idle_unloader is not None:
                self._idle_unloader = idle_unloader
                self._owns_idle_unloader = False
            else:
                self._idle_unloader = ComfyUIIdleUnloader(
                    self.config["base_url"],
                    self.config.get("idle_unload_seconds", 0),
                    api_key=str(self.config.get("api_key") or ""),
                )
                self._owns_idle_unloader = True
        else:
            self._idle_unloader = None
            self._owns_idle_unloader = False

    @staticmethod
    def _resolve_route(raw_route: Any, *, strict: bool = True) -> dict[str, Any] | None:
        if isinstance(raw_route, dict) and set(raw_route) == {"workflow", "mapping"}:
            return raw_route
        try:
            return normalize_workflow_route(raw_route)
        except WorkflowError:
            if strict:
                raise NativeImageError("native_workflow_unconfigured", unconfirmed=False) from None
            return None

    def cancel_idle_unload(self) -> None:
        if self._owns_idle_unloader and self._idle_unloader is not None:
            self._idle_unloader.close_sync()

    def _live(self):
        if self._closed:
            raise NativeImageError("image_provider_stopped")

    @staticmethod
    def _validate_mask_workflow(route):
        workflow, mapping = route["workflow"], route["mapping"]
        fields = mapping.get("fields", {})
        masks = [(name, field) for name, field in fields.items() if field.get("kind") == "mask"]
        sources = [(name, field) for name, field in fields.items() if field.get("kind") == "image"]
        if len(masks) != 1 or len(sources) != 1:
            raise NativeImageError("native_workflow_mask_binding_invalid")
        mask_field = masks[0][1]
        mask_node_id = mask_field.get("node_id")
        if mask_node_id not in workflow:
            raise NativeImageError("native_workflow_mask_binding_invalid")
        mask_cls = workflow[mask_node_id].get("class_type")
        mask_input = mask_field.get("input_name")
        valid_mask = (
            (mask_cls == "ETN_LoadMaskBase64" and mask_input == "mask")
            or (mask_cls in {"LoadImageMask", "LoadImage"} and mask_input == "image")
        )
        if not valid_mask:
            raise NativeImageError("native_workflow_mask_binding_invalid")
        output_node = mapping.get("output_node")
        if not isinstance(output_node, str) or output_node not in workflow:
            raise NativeImageError("native_workflow_mask_binding_invalid")
        active = ancestors(workflow, [output_node])
        if mask_node_id not in active:
            raise NativeImageError("native_workflow_mask_unconnected")

        source_node_id = sources[0][1].get("node_id")
        if mask_cls == "LoadImage" and mask_node_id == source_node_id:
            # Composite single LoadImage must wire its MASK output (slot 1).
            connected = _node_output_connected(workflow, active, mask_node_id, slot_index=1)
        elif mask_cls == "LoadImage":
            # Separate LoadImage mask node may wire MASK (slot 1) or IMAGE (slot 0 -> ImageToMask).
            connected = (
                _node_output_connected(workflow, active, mask_node_id, slot_index=1)
                or _node_output_connected(workflow, active, mask_node_id, slot_index=0)
            )
        else:
            connected = _node_output_connected(workflow, active, mask_node_id, slot_index=0)
        if not connected:
            raise NativeImageError("native_workflow_mask_unconnected")

    @staticmethod
    def _select_comfy_edit_bindings(
        images: list[tuple[str, dict[str, Any]]],
        references: tuple[ReferenceImage, ...],
    ) -> tuple[list[dict[str, str]], list[str]]:
        """Bind references to available ComfyUI image slots with role priority.

        Explicitly role-typed slots must match a reference of that role.
        Generic slots accept remaining references ordered by role priority so
        supplying 2 references to a 1-slot workflow degrades gracefully instead
        of failing with ``native_workflow_bindings_invalid``.
        """
        role_by_slot: dict[str, str] = {}
        for name, field in images:
            declared = field.get("role", "generic")
            role_by_slot[name] = "" if declared in (None, "", "generic") else str(declared)

        remaining_refs = list(references)
        assigned: dict[str, ReferenceImage] = {}

        # Pass 1: satisfy explicitly role-typed slots first.
        for name, _ in images:
            slot_role = role_by_slot[name]
            if not slot_role:
                continue
            match = next((ref for ref in remaining_refs if ref.role == slot_role), None)
            if match is None:
                raise NativeImageError("native_workflow_reference_role_mismatch", unconfirmed=False)
            assigned[name] = match
            remaining_refs.remove(match)

        # Pass 2: fill generic slots using role priority (preserving input order within equal priority).
        prioritized = sorted(
            enumerate(remaining_refs),
            key=lambda pair: (_REFERENCE_ROLE_PRIORITY.get(pair[1].role, 99), pair[0]),
        )
        ordered_remaining = [ref for _, ref in prioritized]
        for name, _ in images:
            if name in assigned:
                continue
            if not ordered_remaining:
                break
            assigned[name] = ordered_remaining.pop(0)

        if len(assigned) != len(images):
            raise NativeImageError("native_workflow_bindings_invalid", unconfirmed=False)

        bindings = [
            {"slot": name, "input_id": assigned[name].reference_id, "role": assigned[name].role}
            for name, _ in images
        ]
        ignored_ids = [ref.reference_id for ref in ordered_remaining]
        return bindings, ignored_ids

    def _plan(self, invocation, references: tuple[ReferenceImage, ...] = ()):
        parameters = {"width": 768, "height": 768, "steps": 24, "cfg_scale": 7,
                      "seed": -1, "batch_size": 1, "denoising_strength": 0.65}
        if tuple(item.reference_id for item in references) != invocation.reference_ids:
            raise NativeImageError("reference_binding_mismatch", unconfirmed=False)
        if invocation.operation == "mask_edit":
            if (len(references) != 2
                    or [item.role for item in references].count("edit_source") != 1
                    or [item.role for item in references].count("edit_mask") != 1):
                raise NativeImageError("native_mask_bindings_invalid", unconfirmed=False)
            source = next(item for item in references if item.role == "edit_source")
            mask = next(item for item in references if item.role == "edit_mask")
            try:
                validate_masked_inputs(source.data, mask.data)
            except NativeImageError as exc:
                raise NativeImageError(exc.code, unconfirmed=False) from None
        if self.backend == "sd_webui":
            configured = self.config.get("parameters", {})
            operation = "edit" if invocation.operation == "mask_edit" else invocation.operation
            shared = {key: value for key, value in configured.items()
                      if key not in {"generate", "edit", "mask_edit"}}
            parameters.update(shared)
            parameters.update(configured.get(operation, {}))
            parameters.update(invocation.parameters)
            requested_ratio = parameters.pop("aspect_ratio", None)
            if (requested_ratio is not None
                    and "width" not in invocation.parameters
                    and "height" not in invocation.parameters):
                width, height = aspect_ratio_dimensions(
                    requested_ratio,
                    base_width=parameters.get("width", 768),
                    base_height=parameters.get("height", 768),
                )
                parameters["width"], parameters["height"] = width, height
            if parameters.keys() - _SD_ALLOWED_PARAMETERS:
                raise NativeImageError("unsupported_image_parameter", unconfirmed=False)
            if invocation.operation == "edit":
                if not references:
                    raise NativeImageError("missing_edit_source", unconfirmed=False)
                if len(references) != 1 and not parameters.get("ip_adapter_enabled"):
                    raise NativeImageError("native_reference_limit", unconfirmed=False)
            if invocation.operation == "mask_edit":
                if (len(references) != 2
                        or [item.role for item in references].count("edit_source") != 1
                        or [item.role for item in references].count("edit_mask") != 1):
                    raise NativeImageError("native_mask_bindings_invalid", unconfirmed=False)
                source = next(item for item in references if item.role == "edit_source")
                mask = next(item for item in references if item.role == "edit_mask")
                return {"operation": invocation.operation, "parameters": parameters,
                        "reference_bindings": [{"slot": "init_images", "input_id": source.reference_id,
                                                "role": "edit_source"}],
                        "edit_region": {"source_input_id": source.reference_id,
                                        "mask_input_id": mask.reference_id}}
            return {"operation": invocation.operation, "parameters": parameters,
                    "reference_bindings": [{"slot": "init_images", "input_id": item.reference_id,
                                            "role": item.role} for item in references]}

        raw_route = self.config.get("workflows", {}).get(invocation.operation)
        if not raw_route:
            raise NativeImageError("native_workflow_unconfigured", unconfirmed=False)
        route = self._resolve_route(raw_route, strict=True)
        fields = route["mapping"].get("fields", {})
        images = sorted((key, item) for key, item in fields.items() if item.get("kind") == "image")
        masks = sorted((key, item) for key, item in fields.items() if item.get("kind") == "mask")
        prompts = [item for item in fields.values() if item.get("kind") == "prompt"]
        valid_prompt_modes = {"replace", "append", "preserve"}
        if (not prompts or "positive_prompt" not in fields
                or fields["positive_prompt"].get("mode", "replace") not in {"replace", "append"}
                or any(item.get("mode", "replace") not in valid_prompt_modes for item in prompts)
                or any(item.get("mode", "replace") != "replace" for _, item in (*images, *masks))):
            raise NativeImageError("native_workflow_bindings_invalid", unconfirmed=False)
        if invocation.operation == "mask_edit":
            try:
                self._validate_mask_workflow(route)
            except NativeImageError as exc:
                raise NativeImageError(exc.code, unconfirmed=False) from None
            if (len(references) != 2 or len(images) != 1 or len(masks) != 1
                    or [item.role for item in references].count("edit_source") != 1
                    or [item.role for item in references].count("edit_mask") != 1):
                raise NativeImageError("native_mask_bindings_invalid", unconfirmed=False)
        elif invocation.operation == "edit" and not references:
            raise NativeImageError("missing_edit_source", unconfirmed=False)
        elif invocation.operation == "edit" and (masks or not images or len(references) < len(images)):
            raise NativeImageError("native_workflow_bindings_invalid", unconfirmed=False)
        elif invocation.operation == "generate" and (masks or images or references):
            raise NativeImageError("native_workflow_bindings_invalid", unconfirmed=False)
        covered_images = {(item["node_id"], item["input_name"]) for _, item in images}
        covered_masks = {(item["node_id"], item["input_name"]) for _, item in masks}
        covered_all = covered_images | covered_masks
        if any(node.get("class_type") in {"LoadImage", "ETN_LoadImageBase64"}
               and (key, "image") not in covered_all for key, node in route["workflow"].items()):
            raise NativeImageError("native_workflow_unbound_reference", unconfirmed=False)
        if any(node.get("class_type") == "ETN_LoadMaskBase64" and (key, "mask") not in covered_masks
               for key, node in route["workflow"].items()):
            raise NativeImageError("native_workflow_unbound_reference", unconfirmed=False)
        if any(node.get("class_type") == "LoadImageMask" and (key, "image") not in covered_masks
               for key, node in route["workflow"].items()):
            raise NativeImageError("native_workflow_unbound_reference", unconfirmed=False)

        ignored_reference_ids: list[str] = []
        if invocation.operation == "mask_edit":
            role_by_slot = {}
            for name, field in images:
                declared_role = field.get("role", "generic")
                role_by_slot[name] = "" if declared_role in (None, "", "generic") else str(declared_role)
            role_by_slot.update({name: "edit_mask" for name, _ in masks})
            reference_by_role = {item.role: item for item in references}
            bindings = []
            for name, _ in (*images, *masks):
                slot_role = role_by_slot[name] or "edit_source"
                if slot_role not in reference_by_role:
                    raise NativeImageError("native_workflow_reference_role_mismatch", unconfirmed=False)
                bindings.append({"slot": name, "input_id": reference_by_role[slot_role].reference_id,
                                 "role": slot_role})
        elif invocation.operation == "edit":
            bindings, ignored_reference_ids = self._select_comfy_edit_bindings(images, references)
        else:
            bindings = []

        configured = self.config.get("parameters", {})
        shared = {key: value for key, value in configured.items()
                  if key not in {"generate", "edit", "mask_edit"}}
        merged_cfg = {**shared, **configured.get(invocation.operation, {})}
        plan_parameters = {**merged_cfg, **dict(invocation.parameters)}
        requested_ratio = plan_parameters.pop("aspect_ratio", None)
        if (requested_ratio is not None
                and "width" not in invocation.parameters
                and "height" not in invocation.parameters):
            width, height = aspect_ratio_dimensions(
                requested_ratio,
                base_width=merged_cfg.get("width", 1024),
                base_height=merged_cfg.get("height", 1024),
            )
            plan_parameters["width"], plan_parameters["height"] = width, height
        plan: dict[str, Any] = {
            "operation": invocation.operation,
            **route,
            "parameters": plan_parameters,
            "reference_bindings": bindings,
        }
        if ignored_reference_ids:
            plan["ignored_reference_ids"] = ignored_reference_ids
        if invocation.operation == "mask_edit":
            reference_by_role = {item.role: item.reference_id for item in references}
            plan["edit_region"] = {"source_input_id": reference_by_role["edit_source"],
                                   "mask_input_id": reference_by_role["edit_mask"]}
        return plan

    def _local_diagnostic(self, reason: str, *, status: int = 0, detail: str = "", extra: dict[str, Any] | None = None) -> dict[str, Any]:
        secrets = (str(self.config.get("api_key") or ""),)
        diag: dict[str, Any] = {
            "endpoint_id": self.backend,
            "status": int(status or 0),
            "reason": str(reason or "backend_error"),
            "detail": redact_comfy_text(detail, secrets, max_chars=300),
            "scope": "endpoint",
        }
        if extra:
            for k, v in extra.items():
                if v not in (None, ""):
                    diag[k] = v
        return diag

    async def execute(self, invocation, references, before_dispatch):
        self._live()
        plan = self._plan(invocation, tuple(references))
        client = GuardedClient(
            self.backend,
            self.config,
            self.directory,
            before_dispatch,
            idle_unloader=self._idle_unloader,
            object_info_cache=self._object_info_cache,
        )
        prompt = {"positive": invocation.prompt, "negative": invocation.negative_prompt}
        reference_bytes = {item.reference_id: item.data for item in references}
        submitted = False
        try:
            if self.backend == "sd_webui":
                submitted = True
                images, receipt = await client.generate_sd(plan, prompt, reference_bytes)
                return BackendResult(tuple(images), receipt={
                    **receipt, **invocation.outfit_prompt_receipt(prompt["positive"], prompt["negative"])})
            workflow = await client.prepare_comfy(plan, prompt, reference_bytes, lambda: None, lambda _: None)
            output_node = plan["mapping"]["output_node"]
            submitted = True
            task_id = await client.submit_comfy(workflow, output_node)
            locator = {
                "backend": self.backend,
                "revision": self.revision,
                "task_id": task_id,
                "output_node": output_node,
                "client_id": client.comfy.client_id if client.comfy is not None else "",
            }
            negative = prompt["negative"] if "negative_prompt" in plan["mapping"]["fields"] else ""
            receipt: dict[str, Any] = {
                "backend": self.backend,
                "task_id": task_id,
                "submission_confirmed": True,
                **invocation.outfit_prompt_receipt(prompt["positive"], negative),
            }
            if plan.get("ignored_reference_ids"):
                receipt["ignored_reference_ids"] = list(plan["ignored_reference_ids"])
            return BackendResult(locator=locator, receipt=receipt)
        except NativeRejected as exc:
            if self.backend == "comfyui" and submitted and self._idle_unloader is not None:
                self._idle_unloader.schedule()
            code = "comfyui_rejected" if self.backend == "comfyui" else "sd_webui_rejected"
            diag = self._local_diagnostic(
                code,
                status=exc.status,
                detail=exc.detail,
                extra={"node_errors": exc.node_errors} if exc.node_errors else None,
            )
            raise NativeImageError(code, diagnostics=(diag,), unconfirmed=False) from None
        except WorkflowError as error:
            raise NativeImageError("native_workflow_mapping_invalid", unconfirmed=False) from error
        except PreparationError as exc:
            if self.backend == "comfyui" and submitted and self._idle_unloader is not None:
                self._idle_unloader.schedule()
            raw_code = getattr(exc, "code", "")
            code = raw_code if isinstance(raw_code, str) and _ERROR_CODE_RE.fullmatch(raw_code) else "backend_result_unconfirmed"
            diags = (self._local_diagnostic(code, status=exc.status, detail=exc.detail),) if exc.detail or exc.status else ()
            raise NativeImageError(code, diagnostics=diags, unconfirmed=submitted) from None
        except BaseException:
            if self.backend == "comfyui" and submitted and self._idle_unloader is not None:
                self._idle_unloader.schedule()
            raise
        finally:
            await client.close()

    async def wait_for_locator(self, locator, authorize, *, timeout_seconds: float) -> bool:
        """Attempt WebSocket-based completion/error wait for ComfyUI tasks.

        Returns ``True`` when WS delivered a terminal outcome (cached for the
        immediately following ``recover`` call), or ``False`` if WS is disabled
        or unsupported so the wait loop uses exponential-backoff HTTP polling.
        """
        self._live()
        if (
            self.backend != "comfyui"
            or locator.get("backend") != self.backend
            or locator.get("revision") != self.revision
            or self.config.get("use_websocket") is False
        ):
            return False
        task_id = str(locator.get("task_id") or "")
        output_node = str(locator.get("output_node") or "")
        if not task_id:
            return False
        client = GuardedClient(
            self.backend,
            self.config,
            self.directory,
            authorize,
            idle_unloader=self._idle_unloader,
            object_info_cache=self._object_info_cache,
        )
        try:
            ws_result = await client.wait_comfy_ws(
                task_id,
                output_node,
                timeout_seconds=timeout_seconds,
                client_id=str(locator.get("client_id") or "") or None,
            )
            if isinstance(ws_result, dict) and ws_result.get("status") in {"completed", "failed"}:
                self._ws_results[task_id] = ws_result
                return True
            return False
        finally:
            await client.close()

    async def recover(self, locator, authorize):
        self._live()
        if self.backend != "comfyui" or locator.get("backend") != self.backend or locator.get("revision") != self.revision:
            raise NativeImageError("native_backend_changed")
        client = GuardedClient(
            self.backend,
            self.config,
            self.directory,
            authorize,
            idle_unloader=self._idle_unloader,
            object_info_cache=self._object_info_cache,
        )
        task_id = locator["task_id"]
        try:
            cached = self._ws_results.pop(task_id, None)
            if cached is not None:
                result = cached
            else:
                result = await client.poll_comfy(task_id, locator["output_node"])
            status = str(result.get("status") or "").strip().lower()
            if status in {"failed", "error", "interrupted", "cancelled"}:
                is_oom = bool(result.get("is_oom")) or "oom" in str(result.get("error", "")).lower() or "out of memory" in str(result.get("error", "")).lower()
                error_code = str(result.get("error_code") or (
                    "comfyui_oom" if is_oom else
                    "comfyui_execution_interrupted" if status in {"interrupted", "cancelled"} else
                    "comfyui_execution_failed"
                ))
                vram_freed = False
                if is_oom and self.config.get("auto_free_on_oom", True):
                    vram_freed = await client.free_comfy_vram(timeout_seconds=1.0)
                detail_text = str(result.get("exception_message") or result.get("error") or error_code)
                diag = self._local_diagnostic(
                    error_code,
                    detail=detail_text,
                    extra={
                        "node_id": str(result.get("node_id") or ""),
                        "node_type": str(result.get("node_type") or ""),
                        "exception_type": str(result.get("exception_type") or ""),
                        "is_oom": is_oom,
                        "vram_free_triggered": vram_freed,
                    },
                )
                raise NativeImageError(error_code, diagnostics=(diag,), unconfirmed=False)
            if status != "completed":
                return BackendResult(locator=locator, receipt={"backend": self.backend, "task_id": task_id, "status": status or "pending"})
            images = []
            for output in result["outputs"]:
                images.append(await client.download_comfy(output["url"]))
            return BackendResult(tuple(images), receipt={"backend": self.backend, "task_id": task_id, "response_received": True})
        finally:
            await client.close()

    async def close(self):
        self._closed = True
        if self._owns_idle_unloader and self._idle_unloader is not None:
            await self._idle_unloader.close()
