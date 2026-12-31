"""Generated image originals for a single authorized proactive contact."""

import asyncio
import base64

from companion_v2.conversation.media.codec import verify_static_original
from companion_v2.conversation.media.models import CapturedImage, ImageDescriptor, PromptImage, fit_static_image_bytes
from companion_v2.conversation.media.output_settings import effective_settings
from companion_v2.conversation.messages import source_from_document
from companion_v2.conversation.multimodal_gate import (
    evaluate_visual_scene_gate,
    evaluate_visual_scene_tier1,
    resolve_gate_engine,
)
from companion_v2.delivery.media import image_manifest
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.refs import SourceRef, VersionRef
import inspect
from companion_v2.references.models import ReferenceRole
from companion_v2.references.prompt_authoring import (
    author_scene_image_prompt,
    detect_image_prompt_mode,
    infer_scene_includes_character,
)
from companion_v2.storage.image_payloads import load_image, store_image


DIAGNOSTIC_PROMPT = "一张轻松的日常静物插画，靠窗的木桌上有一杯热茶和一本打开的书，柔和的自然光，画面中不出现文字。"
CALL_ID = "proactive-image"


def _fit_proactive_image(original, operation_id):
    """Verify the bound receipt and fit the original into a chat image, off the event loop."""
    metadata, raw = original
    try:
        verify_static_original(metadata, raw, operation_id)
    except TaskError as error:
        raise TaskError("proactive_image_original_changed", "proactive image does not match its static receipt") from error
    raw, mime, width, height, content_hash = fit_static_image_bytes(
        raw, metadata["media_type"], metadata["width"], metadata["height"],
        error_code="proactive_image_original_unavailable",
    )
    descriptor = ImageDescriptor(0, mime, width, height, len(raw), content_hash)
    return CapturedImage(descriptor, raw)


class ProactiveImages:
    def __init__(self, runtime, *, app=None):
        self.runtime = runtime
        self.app = app
        self.port = self.quota = None
        self.read_proactive_image = None

    def check(self, context, at, request_hash, *, diagnostic=False, thought_text="", purpose="",
              visual_worthy=None):
        settings = effective_settings(self.runtime, context)
        probability, limit = settings["proactive_probability"], settings["proactive_max_daily"]
        if not diagnostic:
            if not settings["proactive_enabled"]:
                raise TaskError("proactive_image_disabled", "automatic message images are disabled")
            if thought_text or purpose or type(visual_worthy) is bool:
                tier1 = evaluate_visual_scene_tier1(
                    thought_text=thought_text,
                    purpose=purpose,
                    visual_worthy=visual_worthy,
                    diagnostic=False,
                    engine=resolve_gate_engine(self.runtime, context, field="visual_gate_engine"),
                )
                if not tier1.allow:
                    raise TaskError("proactive_image_" + tier1.reason,
                                    "proactive thought lacks visual scene salience")
            sample = int(digest([request_hash, "proactive-generated-image"])[:16], 16) / 2**64
            if sample >= probability:
                raise TaskError("proactive_image_probability", "this contact did not pass the image probability")
        if self.port is None or self.quota is None or not self.port.role_image_route(context):
            raise TaskError("proactive_image_route_unavailable", "no authorized image generation route")
        self.quota.admit_proactive_message(context, at, limit)
        return limit

    def available(self, context, at, request_hash, *, diagnostic=False, thought_text="", purpose=""):
        try:
            self.check(context, at, request_hash, diagnostic=diagnostic,
                       thought_text=thought_text, purpose=purpose)
            return True
        except TaskError:
            if diagnostic:
                raise
            return False

    async def generate(
        self,
        run,
        contact_id,
        prompt,
        request_hash,
        *,
        diagnostic=False,
        subject_mode=None,
        thought_text="",
        body_text="",
        purpose="",
        visual_worthy=None,
        gate_engine=None,
        laya_service=None,
        llm_caller=None,
    ):
        context, at = run.task.spec.context, run.supervisor.now()
        reservation = None
        try:
            limit = self.check(context, at, request_hash, diagnostic=diagnostic,
                               thought_text=thought_text, purpose=purpose,
                               visual_worthy=visual_worthy)
            if not diagnostic:
                engine = resolve_gate_engine(self.runtime, context, override=gate_engine, field="visual_gate_engine")
                gate = await evaluate_visual_scene_gate(
                    thought_text=thought_text,
                    prompt_text=prompt,
                    body_text=body_text,
                    purpose=purpose,
                    visual_worthy=visual_worthy,
                    engine=engine,
                    application=self.app,
                    context=context,
                    laya_service=laya_service,
                    llm_caller=llm_caller,
                    diagnostic=False,
                )
                if not gate.allow:
                    return {
                        "state": "skipped",
                        "code": "proactive_image_" + gate.reason,
                        "gate": gate.to_dict(),
                    }, None

            def guard():
                nonlocal reservation
                run.validate()
                if reservation is None:
                    with self.runtime.transaction():
                        slot = self.quota.reserve_proactive_message(context, run.supervisor.now(), limit)
                        run.begin_effect()
                    reservation = slot

            app = getattr(self.port, "application", None) or self.app
            effective_prompt = prompt
            if diagnostic:
                subject_mode = "scene_only"
            elif subject_mode == "none":
                return {"state": "skipped", "code": "proactive_image_subject_none"}, None
            elif subject_mode == "character_scene":
                subject_mode = "character"
            elif subject_mode not in ("character", "scene_only", "edit_preserve"):
                subject_mode = None if infer_scene_includes_character(prompt) else "scene_only"
            include_character = subject_mode != "scene_only"
            role_profile, persona = (
                ({}, "") if not include_character else await self._character_visuals(app, context, at)
            )
            identity_ref = (
                self._resolve_identity_reference(app, context, at)
                if include_character and not diagnostic
                else None
            )
            message_body = body_text.strip()[:1500] if isinstance(body_text, str) and not diagnostic else ""
            authored = await author_scene_image_prompt(
                app=app,
                port=self.port,
                context=context,
                scene_prompt=prompt,
                message_body=message_body,
                include_character=include_character,
                role_profile=role_profile,
                persona=persona,
                identity=identity_ref,
                at=at,
                source="proactive_image",
                allow_generic_fallback=bool(diagnostic),
            )
            effective_prompt = authored.prompt
            if not diagnostic and not str(effective_prompt or "").strip():
                return {"state": "skipped", "code": "proactive_image_no_visual_subject"}, None
            gen_kwargs = {
                "invocation_id": contact_id,
                "call_id": CALL_ID,
                "on_dispatch": guard,
            }
            if subject_mode is not None and self._accepts_kwarg(self.port.generate_role_image, "subject_mode"):
                gen_kwargs["subject_mode"] = subject_mode
            if message_body and self._accepts_kwarg(self.port.generate_role_image, "message_body"):
                gen_kwargs["message_body"] = message_body
            result = await self.port.generate_role_image(run, effective_prompt, identity_ref, **gen_kwargs)
            captured = result.images[0] if result.state == "succeeded" and result.images else None
            if (result.state == "succeeded" and result.effect == "committed" and not result.images
                    and result.error_code == "host_image_limit" and result.operation_id and result.receipt_ref):
                captured = await asyncio.to_thread(self._recover_original, run.task.spec, result, contact_id)
            if captured is None:
                if result.effect == "not_committed" and reservation is not None:
                    self.quota.release_proactive_message(reservation)
                code = ("proactive_image_result_unknown" if result.state == "unknown"
                        else result.error_code or "proactive_image_generation_failed")
                return {"state": "unknown" if result.state == "unknown" else "failed", "code": code}, None
            if result.source is None:
                return {"state": "failed", "code": "proactive_image_generation_failed"}, None
            marker = await asyncio.to_thread(store_image, self.runtime.data_root, captured.content,
                                             mime_type=captured.descriptor.mime_type)
            identifier = contact_id + "-generated-image"
            source = SourceRef(identifier, "conversation.image", context.scope, VersionRef(identifier, 1), at)
            image = PromptImage(source, result.source.reference, captured.descriptor,
                                base64.b64encode(captured.content).decode("ascii"))
            payload = {"manifest": image_manifest(image), "marker": marker.decode("ascii")}
            if isinstance(effective_prompt, str) and effective_prompt.strip():
                payload["prompt"] = effective_prompt.strip()
            return {"state": "passed"}, payload
        except TaskError as error:
            return {"state": "failed", "code": error.code}, None
        except (ValueError, OSError):
            return {"state": "failed", "code": "proactive_image_generation_failed"}, None

    @staticmethod
    def _accepts_kwarg(func, name: str) -> bool:
        try:
            side_effect = getattr(func, "side_effect", None)
            target = side_effect if callable(side_effect) else func
            sig = inspect.signature(target)
        except (TypeError, ValueError):
            return False
        return any(
            param.kind == inspect.Parameter.VAR_KEYWORD
            or (
                param.name == name
                and param.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
            )
            for param in sig.parameters.values()
        )

    def _recover_original(self, spec, result, contact_id):
        reader = self.read_proactive_image or getattr(self.port, "read_proactive_image", None)
        if not callable(reader):
            return None
        if self._accepts_kwarg(reader, "contact_id"):
            original = reader(spec, result.operation_id, result.receipt_ref, contact_id=contact_id)
        else:
            original = reader(spec, result.operation_id, result.receipt_ref)
        if original is None:
            return None
        if not isinstance(original, tuple) or len(original) != 2:
            raise TaskError("proactive_image_original_changed", "recovered proactive image receipt is invalid")
        return _fit_proactive_image(original, result.operation_id)

    async def _character_visuals(self, app, context, at):
        role_profile = {}
        persona = ""
        if app is None:
            return role_profile, persona
        try:
            profile_ctx = getattr(getattr(app, "messages", None), "role_profile_context", None)
            capture = getattr(profile_ctx, "capture", None)
            if callable(capture):
                snapshot = capture(context, at) or {}
                fields = snapshot.get("fields")
                if isinstance(fields, dict):
                    role_profile = {k: v[:600] for k, v in fields.items() if isinstance(v, str) and v.strip()}
        except Exception:
            role_profile = {}
        try:
            bindings = getattr(getattr(app, "state_maintenance", None), "bindings", None)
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

    def _resolve_identity_reference(self, app, context, at):
        """Return an active character base identity reference id when available."""
        if app is None:
            return None
        references = getattr(app, "references", None)
        ref_settings = getattr(app, "reference_settings", None)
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
        except (TaskError, KeyError, TypeError, ValueError, AttributeError):
            return None

    def read(self, context, original):
        if self.port is None or not self.port.role_image_route(context):
            raise TaskError("proactive_image_route_unavailable", "the authorized generation route is unavailable")
        manifest = original["manifest"]
        try:
            content = load_image(self.runtime.data_root, original["marker"].encode("ascii"))
            return PromptImage(source_from_document(manifest["source"]), source_from_document(manifest["parent"]),
                               ImageDescriptor(**manifest["descriptor"]), base64.b64encode(content).decode("ascii"))
        except (ValueError, OSError, TypeError, KeyError) as error:
            raise TaskError("proactive_image_original_unavailable", "the sealed generated original changed") from error
