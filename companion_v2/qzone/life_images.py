"""Supervised scene image generation for autonomous QQ Zone life posts."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging

from companion_v2.conversation.media.codec import verify_static_original
from companion_v2.conversation.media.models import MAX_SOURCE_IMAGE_EDGE, MAX_SOURCE_IMAGE_PIXELS, fit_static_image_bytes
from companion_v2.execution.models import (
    Lane,
    ProviderBinding,
    SideEffect,
    TaskDefinition,
    TaskError,
    TaskRegistration,
    TaskResult,
    TaskSpec,
    digest,
    require,
)
from companion_v2.execution.runner import ExactTaskRunner
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import ScopeKind
from companion_v2.qzone.images import MAX_IMAGE_BYTES, MIME_FORMATS, PublishImage
from companion_v2.references.models import ReferenceRole
from companion_v2.references.prompt_authoring import (
    _classify_route_name,
    _profile_from_output_configuration,
    _resolve_preferred_route_token,
    author_scene_image_prompt,
    detect_image_prompt_mode,
    normalize_preferred_route,
)


KIND = "qzone.life_image"
CALL_ID = "qzone-life-image"
TASK_PREFIX = CALL_ID + "-"
INVOCATION_PREFIX = "qzone-life-img-"
TIMEOUT = 300
MAX_PROMPT_CHARS = 1500
logger = logging.getLogger(__name__)


class QzoneLifeImageGenerator:
    """Generate one scene image under the role's proactive image quota."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.port = None
        self.quota = None
        self.app = None
        self.runner = None
        self._pending = {}
        self._results = {}
        self.closed = False
        self.registrations = (
            TaskRegistration(
                TaskDefinition(
                    KIND,
                    KIND,
                    "extension.tool.invoke",
                    Lane.BACKGROUND,
                    side_effect=SideEffect.EXTERNAL_NETWORK,
                    binding=ProviderBinding(KIND, "host.image", "1", "qzone-life-image-v1"),
                    timeout_seconds=TIMEOUT,
                    max_attempts=1,
                    concurrency=1,
                ),
                self.validate,
            ),
        )

    def attach(self, app):
        self.app = app
        self.quota = getattr(getattr(app, "messages", None), "image_quota", None)
        self.runner = ExactTaskRunner(
            app.tasks,
            frozenset({KIND}),
            self._generate,
            waiting=app.background_waiting,
        )

    def _base_identity_id(self, context, at):
        if self.app is None:
            return None
        references = getattr(self.app, "references", None)
        ref_settings = getattr(self.app, "reference_settings", None)
        if references is None or ref_settings is None:
            return None
        try:
            if not ref_settings.read(context, at).get("enabled"):
                return None
            assets = references.list_assets(context, role=ReferenceRole.IDENTITY)
            owner = references.owner(context)
            for asset in assets:
                if references.assets.usage_of(owner, asset.asset_id).get("base_identity"):
                    return asset.asset_id
            return assets[0].asset_id if assets else None
        except (TaskError, KeyError, TypeError, ValueError):
            return None

    def _route(self, context, at, *, include_character=False):
        if self.closed or self.port is None or self.app is None or self.runner is None:
            return None, None
        if getattr(self.app, "state", "") != "running":
            return None, None
        if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None, None
        identity = self._base_identity_id(context, at) if include_character else None
        if identity is not None:
            declaration = self.port.role_image_route(context, identity)
            if declaration is not None:
                return declaration, identity
        declaration = self.port.role_image_route(context, None)
        return (declaration, None) if declaration is not None else (None, None)

    @staticmethod
    def _normalize_route_or_fallback(preferred_route):
        if preferred_route is None or preferred_route == "":
            return ""
        try:
            return normalize_preferred_route(preferred_route)
        except ValueError:
            logger.debug(
                "[CompanionV2] 生活说说生图路线配置无效，回退全局队列 route=%r",
                preferred_route,
            )
            return ""

    def _inspect_preferred_route_availability(self, *, operation, preferred_route):
        """Inspect ``preferred_route`` against live output configuration when exposed.

        Returns ``False`` only when the image backend exposes an output configuration
        showing that neither ``preferred_route`` nor any global fallback route is usable.
        """
        api_fn = getattr(self.port, "image_extension_api", None)
        if not callable(api_fn):
            return True
        try:
            api = api_fn()
            cfg_fn = getattr(api, "output_configuration", None) if api is not None else None
            cfg = cfg_fn() if callable(cfg_fn) else None
        except Exception:
            return True
        if not isinstance(cfg, dict):
            return True
        settings = cfg.get("settings") if isinstance(cfg.get("settings"), dict) else cfg
        if isinstance(settings, dict) and settings.get("enabled") is False:
            return False
        if preferred_route:
            nai = cfg.get("nai") if isinstance(cfg.get("nai"), dict) else {}
            op_routes = settings.get("operation_routes") if isinstance(settings, dict) else None
            route_op = "generate" if operation == "generate" else "edit"
            routes = []
            if isinstance(op_routes, dict):
                raw_routes = op_routes.get(route_op) or op_routes.get("generate") or ()
                if isinstance(raw_routes, (list, tuple)):
                    routes = [r for r in raw_routes if isinstance(r, str)]
            matched = _resolve_preferred_route_token(preferred_route, routes)
            target_token = matched or preferred_route
            preferred_profile = _classify_route_name(
                target_token,
                settings=settings if isinstance(settings, dict) else {},
                nai=nai,
                operation=operation,
            )
            if preferred_profile is None:
                logger.debug(
                    "[CompanionV2] 生活说说指定生图路线当前不可用，将回退全局生图队列 preferred_route=%s operation=%s",
                    preferred_route,
                    operation,
                )
        return _profile_from_output_configuration(
            cfg,
            operation=operation,
            preferred_route=preferred_route or None,
        ) is not None

    def available(self, context, at, *, include_character=False, preferred_route=""):
        declaration, identity = self._route(context, at, include_character=include_character)
        if declaration is None:
            return False
        cleaned_route = self._normalize_route_or_fallback(preferred_route)
        if cleaned_route:
            operation = "edit" if identity else "generate"
            if not self._inspect_preferred_route_availability(
                operation=operation,
                preferred_route=cleaned_route,
            ):
                return False
        if self.quota is not None:
            try:
                self.quota.admit_proactive(context, at)
            except TaskError:
                return False
        return True

    @outcome
    def validate(self, spec, at):
        self.app.require_running()
        if self.closed:
            raise TaskError("qzone_life_image_closed", "life image generator is closed")
        if spec.task_id not in self._pending:
            raise TaskError("qzone_life_image_unavailable", "life image request is no longer active")
        return True

    async def generate(self, context, prompt, *, operation_key, include_character=False, preferred_route=""):
        cleaned = " ".join(str(prompt or "").split())[:MAX_PROMPT_CHARS]
        if not cleaned:
            return None
        cleaned_route = self._normalize_route_or_fallback(preferred_route)
        at = self.app.now() if callable(getattr(self.app, "now", None)) else self.app.tasks.now()
        declaration, identity = self._route(context, at, include_character=include_character)
        if declaration is None:
            return None
        if self.quota is not None:
            try:
                self.quota.admit_proactive(context, at)
            except TaskError:
                return None
        suffix = digest([context.key, operation_key])
        task_id = TASK_PREFIX + suffix
        invocation_id = INVOCATION_PREFIX + suffix
        if self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id=?", (task_id,)) is not None:
            return self._results.get(task_id)
        self._pending[task_id] = (cleaned, identity, bool(include_character), cleaned_route)
        try:
            with self.runtime.transaction():
                require(
                    self.app.tasks.submit(
                        TaskSpec(
                            task_id,
                            context,
                            KIND,
                            invocation_id,
                            operation_key,
                            at,
                            at + timedelta(seconds=TIMEOUT),
                        )
                    )
                )
            run_outcome = await self.runner.run(context, task_id)
            if not run_outcome.is_success:
                return None
            return self._results.pop(task_id, None)
        except Exception as error:  # noqa: BLE001 - image generation degrades cleanly to text-only
            logger.warning("[CompanionV2] 生活说说配图生成失败 error_type=%s", type(error).__name__)
            return None
        finally:
            self._pending.pop(task_id, None)
            self._results.pop(task_id, None)

    async def _character_visuals(self, context, at):
        role_profile = {}
        persona = ""
        if self.app is None:
            return role_profile, persona
        try:
            messages = getattr(self.app, "messages", None)
            profile_ctx = getattr(messages, "role_profile_context", None)
            capture = getattr(profile_ctx, "capture", None)
            if callable(capture):
                snapshot = capture(context, at) or {}
                fields = snapshot.get("fields")
                if isinstance(fields, dict):
                    role_profile = {k: v[:600] for k, v in fields.items() if isinstance(v, str) and v.strip()}
        except Exception:
            role_profile = {}
        try:
            maintenance = getattr(self.app, "state_maintenance", None)
            bindings = getattr(maintenance, "bindings", None)
            if isinstance(bindings, dict):
                binding = bindings.get(context.key)
                if binding is not None and binding[0] == context and isinstance(binding[1], str):
                    persona = binding[1][:3200]
            if not persona and callable(getattr(self.port, "outfit_persona", None)):
                fetched = await self.port.outfit_persona(context)
                if isinstance(fetched, str):
                    persona = fetched[:3200]
        except Exception:
            persona = ""
        return role_profile, persona

    async def _generate(self, run):
        spec = run.task.spec
        context = spec.context
        at = self.app.now() if callable(getattr(self.app, "now", None)) else self.app.tasks.now()
        raw_prompt, identity, include_character, preferred_route = self._pending[spec.task_id]
        if self.quota is not None:
            self.quota.admit_proactive(context, at)
        operation = "edit" if identity else "generate"
        if detect_image_prompt_mode(
            app=self.app,
            port=self.port,
            context=context,
            operation=operation,
            preferred_route=preferred_route,
        ).is_tag_based:
            role_profile, persona = (
                await self._character_visuals(context, at) if include_character else ({}, "")
            )
            authored = await author_scene_image_prompt(
                app=self.app,
                port=self.port,
                context=context,
                scene_prompt=raw_prompt,
                include_character=include_character,
                role_profile=role_profile,
                persona=persona,
                identity=identity,
                at=at,
                source="qzone_life_image",
                preferred_route=preferred_route,
            )
            prompt = authored.prompt
        else:
            prompt = raw_prompt
        gen_kwargs = {
            "invocation_id": spec.request_ref,
            "call_id": CALL_ID,
            "subject_mode": "character" if include_character else "scene_only",
        }
        if preferred_route:
            gen_kwargs["preferred_route"] = preferred_route
        result = await self.port.generate_role_image(
            run,
            prompt,
            identity,
            **gen_kwargs,
        )
        image = await asyncio.to_thread(self._publish_image, spec, result)
        if image is None:
            if result.effect == "not_committed" and result.receipt_ref:
                return TaskResult("failed", effect="not_committed", receipt_ref=result.receipt_ref)
            return TaskResult("uncertain", effect="unknown", receipt_ref=result.receipt_ref)
        with self.runtime.transaction():
            run.validate()
            run.record_operation(result.operation_id)
            self._results[spec.task_id] = image
        return TaskResult(
            "succeeded",
            effect="committed",
            result_ref=spec.request_ref,
            operation_id=result.operation_id,
            receipt_ref=result.receipt_ref,
        )

    def _publish_image(self, spec, result):
        if result.state != "succeeded":
            return None
        if result.images:
            captured = result.images[0]
            return PublishImage.read(captured.content, mime_type=captured.descriptor.mime_type, generated=True)
        reader = getattr(self.port, "read_qzone_life_image", None)
        if (result.effect != "committed" or result.error_code != "host_image_limit"
                or not result.operation_id or not result.receipt_ref or not callable(reader)):
            return None
        try:
            original = reader(spec, result.operation_id, result.receipt_ref)
        except TaskError:
            raise
        except Exception as error:
            # The operation was committed. Preserve the receipt if its native reader is unavailable.
            logger.warning("QZone life image receipt unavailable error_type=%s", type(error).__name__)
            return None
        if not isinstance(original, tuple) or len(original) != 2:
            return None
        metadata, raw = original
        try:
            verify_static_original(metadata, raw, result.operation_id)
            raw, mime, width, height, content_hash = fit_static_image_bytes(
                raw, metadata["media_type"], metadata["width"], metadata["height"],
                max_bytes=MAX_IMAGE_BYTES, max_edge=MAX_SOURCE_IMAGE_EDGE, max_pixels=MAX_SOURCE_IMAGE_PIXELS,
                allowed_mimes=frozenset(MIME_FORMATS), error_code="qzone_image_invalid",
            )
        except TaskError as error:
            raise TaskError("qzone_image_invalid", "生活图与静态图片回执不一致") from error
        return PublishImage(raw, mime, width, height, content_hash)

    @property
    def active_handles(self):
        return self.runner.active_handles if self.runner is not None else ()

    def cancel_running(self):
        self.closed = True

    async def close(self):
        self.cancel_running()
        if self.runner is not None:
            await self.runner.close()


__all__ = ["CALL_ID", "KIND", "QzoneLifeImageGenerator"]
