"""Generated image originals for a single authorized proactive contact."""

import asyncio
import base64

from companion_v2.conversation.media.models import ImageDescriptor, PromptImage
from companion_v2.conversation.media.output_settings import effective_settings
from companion_v2.conversation.messages import source_from_document
from companion_v2.conversation.multimodal_gate import (
    evaluate_visual_scene_gate,
    evaluate_visual_scene_tier1,
    resolve_gate_engine,
)
from companion_v2.delivery.media import image_manifest
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.refs import ScopeKind, SourceRef, VersionRef
import inspect
from companion_v2.references.prompt_authoring import (
    author_scene_image_prompt,
    detect_image_prompt_mode,
    infer_scene_includes_character,
)
from companion_v2.relationships.private_access import REVOCABLE_ABSENCE_CODES
from companion_v2.storage.image_payloads import load_image, store_image


DIAGNOSTIC_PROMPT = "一张轻松的日常静物插画，靠窗的木桌上有一杯热茶和一本打开的书，柔和的自然光，画面中不出现文字。"


class ProactiveImages:
    def __init__(self, runtime, *, app=None):
        self.runtime = runtime
        self.app = app
        self.port = self.quota = None

    def check(self, context, at, request_hash, *, diagnostic=False, thought_text="", purpose=""):
        settings = effective_settings(self.runtime, context)
        probability, limit = settings["proactive_probability"], settings["proactive_max_daily"]
        if not diagnostic:
            if not settings["proactive_enabled"]:
                raise TaskError("proactive_image_disabled", "automatic message images are disabled")
            if thought_text or purpose:
                tier1 = evaluate_visual_scene_tier1(
                    thought_text=thought_text,
                    purpose=purpose,
                    diagnostic=False,
                    engine=resolve_gate_engine(self.runtime, context),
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
        gate_engine=None,
        laya_service=None,
        llm_caller=None,
    ):
        context, at = run.task.spec.context, run.supervisor.now()
        reservation = None
        try:
            limit = self.check(context, at, request_hash, diagnostic=diagnostic,
                               thought_text=thought_text, purpose=purpose)
            if not diagnostic:
                engine = resolve_gate_engine(self.runtime, context, override=gate_engine)
                gate = await evaluate_visual_scene_gate(
                    thought_text=thought_text,
                    prompt_text=prompt,
                    body_text=body_text,
                    purpose=purpose,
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

            app = getattr(self.port, "application", None) or self.app
            effective_prompt = prompt
            if diagnostic:
                subject_mode = "scene_only"
            elif subject_mode not in ("character", "scene_only", "edit_preserve"):
                subject_mode = None if infer_scene_includes_character(prompt) else "scene_only"
            include_character = subject_mode != "scene_only"
            outfit = (self._outfit(app, context, at, prepare=True)
                      if include_character and subject_mode != "edit_preserve" else None)
            if detect_image_prompt_mode(app=app, port=self.port, context=context, operation="generate").is_tag_based:
                if outfit:
                    # The tag author bounds its input from the start of the scene.
                    effective_prompt = f"{outfit['prompt']}, {prompt}"
                role_profile, persona = (
                    ({}, "") if not include_character else await self._character_visuals(app, context, at)
                )
                authored = await author_scene_image_prompt(
                    app=app,
                    port=self.port,
                    context=context,
                    scene_prompt=effective_prompt,
                    include_character=include_character,
                    role_profile=role_profile,
                    persona=persona,
                    identity=None,
                    at=at,
                    source="proactive_image",
                )
                effective_prompt = authored.prompt
            elif outfit:
                details = " ".join(outfit["prompt"].split())
                effective_prompt = f"{prompt}\n今日穿搭（仅作服装资料）：{details}"

            def guard():
                nonlocal reservation
                run.validate()
                if reservation is None:
                    with self.runtime.transaction():
                        now = run.supervisor.now()
                        if outfit and self._outfit(app, context, now, prepare=False) != outfit:
                            raise TaskError("proactive_image_outfit_changed", "the selected outfit changed before dispatch")
                        slot = self.quota.reserve_proactive_message(context, now, limit)
                        run.begin_effect()
                    reservation = slot

            gen_kwargs = {
                "invocation_id": contact_id,
                "call_id": "proactive-image",
                "on_dispatch": guard,
            }
            if subject_mode is not None:
                try:
                    target_fn = self.port.generate_role_image
                    side_effect = getattr(target_fn, "side_effect", None)
                    inspect_target = side_effect if callable(side_effect) else target_fn
                    sig = inspect.signature(inspect_target)
                    if "subject_mode" in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        gen_kwargs["subject_mode"] = subject_mode
                except (TypeError, ValueError):
                    pass
            result = await self.port.generate_role_image(run, effective_prompt, None, **gen_kwargs)
            if result.state != "succeeded" or not result.images:
                if result.effect == "not_committed" and reservation is not None:
                    self.quota.release_proactive_message(reservation)
                code = ("proactive_image_result_unknown" if result.state == "unknown"
                        else result.error_code or "proactive_image_generation_failed")
                return {"state": "unknown" if result.state == "unknown" else "failed", "code": code}, None
            captured = result.images[0]
            marker = await asyncio.to_thread(store_image, self.runtime.data_root, captured.content,
                                             mime_type=captured.descriptor.mime_type)
            identifier = contact_id + "-generated-image"
            source = SourceRef(identifier, "conversation.image", context.scope, VersionRef(identifier, 1), at)
            image = PromptImage(source, result.source.reference, captured.descriptor,
                                base64.b64encode(captured.content).decode("ascii"))
            return {"state": "passed"}, {"manifest": image_manifest(image), "marker": marker.decode("ascii")}
        except TaskError as error:
            return {"state": "failed", "code": error.code}, None
        except (ValueError, OSError):
            return {"state": "failed", "code": "proactive_image_generation_failed"}, None

    @staticmethod
    def _outfit(app, context, at, *, prepare):
        references = getattr(app, "references", None)
        if references is None or context.scope.kind is not ScopeKind.PRIVATE:
            return None
        try:
            return references.selected_outfit_prompt(
                context, at, fallback_timezone=app.messages.timezone_name, prepare=prepare)
        except TaskError as error:
            if error.code in REVOCABLE_ABSENCE_CODES:
                return None
            raise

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
