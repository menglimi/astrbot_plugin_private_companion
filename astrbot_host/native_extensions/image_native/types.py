"""Internal image values; the public provider contract belongs to the V2 host."""
from __future__ import annotations

import hashlib
import io
import json
import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Callable, Mapping

from PIL import Image, ImageChops


# The provider port stays independent of V2 core types; this mirrors
# ``companion_v2.conversation.media.models.MAX_REFERENCE_IMAGES`` and both are
# asserted equal by the protocol tests.
MAX_REFERENCE_IMAGES = 16
MAX_SUBJECT_LABEL = 60
MAX_ARTIFACT_BYTES = 50 * 1024 * 1024
MAX_ARTIFACT_PIXELS = 40_000_000
ASPECT_RATIOS = ("1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9")
MAX_PREFERRED_ROUTE_CHARS = 64
MAX_NAI_CHARACTERS = 6
MAX_NAI_CHARACTER_PROMPT_CHARS = 1200


def normalize_preferred_route(value: Any) -> str:
    """Validate optional preferred_route; empty or blank text means default order."""
    if (type(value) is not str or len(value) > MAX_PREFERRED_ROUTE_CHARS
            or any(ch in value for ch in ("\x00", "\r", "\n"))):
        raise NativeImageError("invalid_preferred_route", unconfirmed=False)
    return value.strip()


def normalize_characters(value: Any, *, allow_tuple: bool = True) -> tuple[dict[str, Any], ...]:
    """Validate and normalize optional NAI multi-character slot entries."""
    allowed_containers = (list, tuple) if allow_tuple else (list,)
    if type(value) not in allowed_containers:
        raise NativeImageError("invalid_image_characters", unconfirmed=False)
    if not value:
        return ()
    if len(value) > MAX_NAI_CHARACTERS:
        raise NativeImageError("invalid_image_characters", unconfirmed=False)
    normalized = []
    for item in value:
        if type(item) is not dict:
            raise NativeImageError("invalid_image_characters", unconfirmed=False)
        if set(item) - {"prompt", "x", "y"} or "prompt" not in item:
            raise NativeImageError("invalid_image_characters", unconfirmed=False)
        raw_prompt = item["prompt"]
        if type(raw_prompt) is not str or "\x00" in raw_prompt:
            raise NativeImageError("invalid_image_characters", unconfirmed=False)
        cleaned_prompt = raw_prompt.strip()
        if not cleaned_prompt or len(cleaned_prompt) > MAX_NAI_CHARACTER_PROMPT_CHARS:
            raise NativeImageError("invalid_image_characters", unconfirmed=False)
        coords = {}
        for axis in ("x", "y"):
            if axis not in item:
                coords[axis] = 0.5
                continue
            raw_coord = item[axis]
            if type(raw_coord) not in (int, float):
                raise NativeImageError("invalid_image_characters", unconfirmed=False)
            if type(raw_coord) is float and not math.isfinite(raw_coord):
                raise NativeImageError("invalid_image_characters", unconfirmed=False)
            clamped = round(float(max(0.0, min(1.0, raw_coord))), 3)
            coords[axis] = 0.0 if clamped == 0.0 else clamped
        normalized.append({"prompt": cleaned_prompt, "x": coords["x"], "y": coords["y"]})
    return tuple(normalized)


def aspect_ratio_dimensions(
    aspect_ratio: str,
    *,
    base_width: int = 1024,
    base_height: int = 1024,
    multiple: int = 64,
    min_side: int = 512,
    max_side: int = 1920,
) -> tuple[int, int]:
    """Compute area-preserving multiple-of-N canvas dimensions for one standard ratio."""
    if type(aspect_ratio) is not str or aspect_ratio not in ASPECT_RATIOS:
        raise NativeImageError("invalid_aspect_ratio", unconfirmed=False)
    rw, rh = (int(part) for part in aspect_ratio.split(":", 1))
    safe_w = base_width if type(base_width) is int and base_width > 0 else 1024
    safe_h = base_height if type(base_height) is int and base_height > 0 else 1024
    max_area = max(min_side * min_side, safe_w * safe_h)
    target_ratio = rw / rh
    ideal_w = math.sqrt(max_area * target_ratio)
    ideal_h = math.sqrt(max_area / target_ratio)

    def _candidates(value: float) -> tuple[int, ...]:
        low = max(min_side, min(max_side, (int(value) // multiple) * multiple))
        high = max(min_side, min(max_side, ((int(math.ceil(value)) + multiple - 1) // multiple) * multiple))
        return (low,) if low == high else (low, high)

    best: tuple[tuple[float, int, float, float], int, int] | None = None
    w_cands = _candidates(ideal_w)
    h_cands = _candidates(ideal_h)
    for w in w_cands:
        for h in h_cands:
            area = w * h
            if area > max_area:
                continue
            error = abs(math.log((w / h) / target_ratio))
            rank = (error, -area, abs(w - ideal_w), abs(h - ideal_h))
            if best is None or rank < best[0]:
                best = (rank, w, h)
    if best is not None:
        return best[1], best[2]
    # Fallback when min_side * min_side is tight: clamp the lower pair.
    return w_cands[0], h_cands[0]


class NativeImageError(ValueError):
    """A failed image attempt plus what is safe to do with it.

    ``unconfirmed`` is the retry-safety flag.  It defaults to ``True`` and only
    a caller holding *positive* evidence that the provider never executed the
    request (a definitive 4xx refusal, a local validation failure, an authority
    revocation) may pass ``False``.  The owner turns a confirmed refusal into
    ``failed`` (safe to retry, nothing was billed) and keeps everything else
    ``unknown`` (never retried, may already be billed).  Flipping the default
    would quietly turn a possibly-billed attempt into a retry, so the default
    stays conservative.

    ``diagnostics`` carries per-endpoint, already-redacted evidence:
    ``{"endpoint_id", "status", "reason", "detail"}``.  It is stored on the
    failed/unknown operation receipt for operators and the dashboard test API;
    it never enters the model-facing receipt contract.
    """

    def __init__(self, code: str, *, diagnostics=(), unconfirmed: bool = True):
        super().__init__(code)
        self.code = code
        self.diagnostics = tuple(dict(item) for item in diagnostics)
        self.unconfirmed = bool(unconfirmed)


def document(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError, UnicodeError) as exc:
        raise NativeImageError("invalid_image_request") from exc


def fingerprint(value: Any) -> str:
    return hashlib.sha256(document(value).encode("utf-8")).hexdigest()


def require_text(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\x00" in value:
        raise NativeImageError("invalid_" + label)
    return value


def inspect_image(raw: bytes, *, max_pixels: int = MAX_ARTIFACT_PIXELS) -> dict:
    if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_ARTIFACT_BYTES:
        raise NativeImageError("image_size_limit")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            media_type = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}.get(image.format)
            if not media_type or image.width * image.height > max_pixels:
                raise ValueError("unsupported image")
            width, height, frames = image.width, image.height, getattr(image, "n_frames", 1)
            image.verify()
        return {"sha256": hashlib.sha256(raw).hexdigest(), "size_bytes": len(raw),
                "media_type": media_type, "width": width, "height": height, "frame_count": frames}
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise NativeImageError("image_invalid") from exc


def validate_masked_inputs(source: bytes, mask: bytes) -> None:
    """Reject unusable masks before either backend uploads or submits them."""
    decoded = []
    try:
        for raw in (source, mask):
            with Image.open(io.BytesIO(raw)) as image:
                image.load()
                if (getattr(image, "n_frames", 1) != 1 or image.getexif().get(274, 1) not in (None, 1)
                        or image.mode not in {"RGB", "L"} or image.width * image.height > 40_000_000):
                    raise ValueError("unsupported masked image")
                decoded.append(image.copy())
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise NativeImageError("edit_mask_invalid") from exc

    source_image, mask_image = decoded
    if source_image.size != mask_image.size:
        raise NativeImageError("mask_dimension_mismatch")
    if mask_image.mode == "RGB":
        red, green, blue = mask_image.split()
        if ImageChops.difference(red, green).getbbox() or ImageChops.difference(red, blue).getbbox():
            raise NativeImageError("edit_mask_invalid")
        mask_image = red
    low, high = mask_image.getextrema()
    if low != 0 or high == 0:
        raise NativeImageError("edit_mask_empty")


_VALID_REFERENCE_ROLES = frozenset({
    "identity", "co_character", "outfit", "pose", "scene", "style", "background",
    "continuity", "edit_source", "edit_mask",
})
_VALID_OUTFIT_LOCKS = frozenset({"", "request", "reference"})


def _validate_subject_label(value: Any, error_code: str) -> str:
    if (type(value) is not str or len(value) > MAX_SUBJECT_LABEL
            or "\x00" in value or "\n" in value or "\r" in value):
        raise NativeImageError(error_code)
    return value.strip()


def _validate_outfit_lock(value: Any, error_code: str) -> str:
    if type(value) is not str or value not in _VALID_OUTFIT_LOCKS:
        raise NativeImageError(error_code)
    return value


@dataclass(frozen=True, slots=True)
class ReferenceImage:
    """Only the trusted host can resolve a reference to original bytes."""

    reference_id: str
    data: bytes = field(repr=False)
    source_key: str
    sha256: str
    role: str = "edit_source"
    subject_label: str = ""
    outfit_lock: str = ""

    def metadata(self) -> dict:
        require_text(self.reference_id, "reference_id")
        require_text(self.source_key, "reference_source")
        if self.role not in _VALID_REFERENCE_ROLES:
            raise NativeImageError("invalid_reference_role")
        subject_label = _validate_subject_label(self.subject_label, "invalid_subject_label")
        outfit_lock = _validate_outfit_lock(self.outfit_lock, "invalid_reference_offer")
        info = inspect_image(self.data)
        if self.sha256 != info["sha256"]:
            raise NativeImageError("reference_fingerprint_mismatch")
        result = {"reference_id": self.reference_id, "source_key": self.source_key, "role": self.role, **info}
        if subject_label:
            result["subject_label"] = subject_label
        if outfit_lock:
            result["outfit_lock"] = outfit_lock
        return result


@dataclass(frozen=True, slots=True)
class ReferenceOffer:
    """Hash-bound metadata persisted before the host releases one-use bytes."""

    reference_id: str
    source_key: str
    sha256: str
    role: str = "edit_source"
    subject_label: str = ""
    outfit_lock: str = ""

    def metadata(self) -> dict:
        require_text(self.reference_id, "reference_id")
        require_text(self.source_key, "reference_source")
        if (len(self.sha256) != 64 or any(char not in "0123456789abcdef" for char in self.sha256)
                or self.role not in _VALID_REFERENCE_ROLES):
            raise NativeImageError("invalid_reference_offer")
        subject_label = _validate_subject_label(self.subject_label, "invalid_reference_offer")
        outfit_lock = _validate_outfit_lock(self.outfit_lock, "invalid_reference_offer")
        result = {"reference_id": self.reference_id, "source_key": self.source_key,
                  "sha256": self.sha256, "role": self.role}
        if subject_label:
            result["subject_label"] = subject_label
        if outfit_lock:
            result["outfit_lock"] = outfit_lock
        return result


DAILY_OUTFIT_CALL_ID = "daily-outfit"


@dataclass(frozen=True, slots=True)
class ImageInvocation:
    scope_key: str
    request_id: str
    invocation_id: str
    origin_key: str
    operation: str
    prompt: str
    negative_prompt: str = ""
    parameters: Mapping[str, Any] = field(default_factory=dict)
    reference_ids: tuple[str, ...] = ()
    envelope: Mapping[str, Any] = field(default_factory=dict)
    model_call: Callable | None = field(default=None, compare=False, repr=False)

    def __post_init__(self):
        for name in ("scope_key", "request_id", "invocation_id", "origin_key", "prompt"):
            require_text(getattr(self, name), name)
        if self.operation not in {"generate", "edit", "mask_edit"}:
            raise NativeImageError("unsupported_image_operation")
        if not isinstance(self.negative_prompt, str):
            raise NativeImageError("invalid_negative_prompt")
        if not isinstance(self.parameters, Mapping):
            raise NativeImageError("invalid_image_parameters")
        raw_params = dict(self.parameters)
        normalized_characters: tuple[dict[str, Any], ...] = ()
        if "characters" in raw_params:
            if self.operation != "generate":
                raise NativeImageError("unsupported_image_parameter")
            normalized_characters = normalize_characters(raw_params.pop("characters"), allow_tuple=True)
        params = json.loads(document(raw_params))
        allowed = {
            "width", "height", "aspect_ratio", "preferred_route", "steps", "cfg_scale", "cfg",
            "guidance", "distilled_cfg_scale", "seed", "batch_size",
            "sampler_name", "scheduler", "denoising_strength", "denoise",
            # Hires.fix (SD WebUI / Forge)
            "enable_hr", "hr_scale", "hr_upscaler", "hr_second_pass_steps", "hr_denoising_strength",
            # Safe model/VAE/CLIP override sub-object (SD WebUI / Forge)
            "override_settings",
            # Inpaint quality controls (SD WebUI / Forge)
            "mask_blur", "inpaint_full_res", "inpaint_full_res_padding",
            "inpainting_fill", "inpainting_mask_invert", "resize_mode",
            # Controlled extension bridges (assembled server-side into alwayson_scripts)
            "adetailer_enabled", "adetailer_model",
            "ip_adapter_enabled", "ip_adapter_model", "ip_adapter_weight",
        }
        if params.keys() - allowed:
            raise NativeImageError("unsupported_image_parameter")
        if self.operation == "mask_edit" and ("aspect_ratio" in params or "preferred_route" in params):
            raise NativeImageError("unsupported_image_parameter")
        if "preferred_route" in params:
            cleaned_route = normalize_preferred_route(params["preferred_route"])
            if cleaned_route:
                params["preferred_route"] = cleaned_route
            else:
                params.pop("preferred_route", None)
        for name, value in params.items():
            if name == "preferred_route":
                continue
            if name in {"sampler_name", "scheduler", "hr_upscaler", "adetailer_model", "ip_adapter_model"}:
                require_text(value, name)
                if len(value) > 160:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "aspect_ratio":
                if type(value) is not str or value not in ASPECT_RATIOS:
                    raise NativeImageError("invalid_aspect_ratio")
            elif name in {"enable_hr", "inpaint_full_res", "adetailer_enabled", "ip_adapter_enabled"}:
                if type(value) is not bool:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "override_settings":
                if type(value) is not dict or value.keys() - {"sd_model_checkpoint", "sd_vae", "CLIP_stop_at_last_layers"}:
                    raise NativeImageError("invalid_image_parameter")
                for sub_key, sub_val in value.items():
                    if sub_key == "CLIP_stop_at_last_layers":
                        if type(sub_val) is not int or not 1 <= sub_val <= 12:
                            raise NativeImageError("invalid_image_parameter")
                    else:
                        if type(sub_val) is not str or len(sub_val) > 240 or "\x00" in sub_val:
                            raise NativeImageError("invalid_image_parameter")
            elif name in {"cfg_scale", "cfg", "guidance", "distilled_cfg_scale"}:
                if type(value) not in {int, float} or not math.isfinite(float(value)) or not 0 <= float(value) <= 30:
                    raise NativeImageError("invalid_image_parameter")
            elif name in {"denoising_strength", "denoise", "hr_denoising_strength"}:
                if type(value) not in {int, float} or not math.isfinite(float(value)) or not 0 <= float(value) <= 1:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "hr_scale":
                if type(value) not in {int, float} or not math.isfinite(float(value)) or not 1.0 <= float(value) <= 4.0:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "ip_adapter_weight":
                if type(value) not in {int, float} or not math.isfinite(float(value)) or not 0.0 <= float(value) <= 2.0:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "hr_second_pass_steps":
                if type(value) is not int or not 0 <= value <= 150:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "mask_blur":
                if type(value) is not int or not 0 <= value <= 64:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "inpaint_full_res_padding":
                if type(value) is not int or not 0 <= value <= 256:
                    raise NativeImageError("invalid_image_parameter")
            elif name in {"inpainting_fill", "resize_mode"}:
                if type(value) is not int or not 0 <= value <= 3:
                    raise NativeImageError("invalid_image_parameter")
            elif name == "inpainting_mask_invert":
                if type(value) is not int or value not in (0, 1):
                    raise NativeImageError("invalid_image_parameter")
            elif type(value) is not int or value < (-1 if name == "seed" else 1):
                raise NativeImageError("invalid_image_parameter")
        if normalized_characters:
            params["characters"] = normalized_characters
        references = tuple(self.reference_ids)
        if any(not isinstance(value, str) or not value for value in references) or len(set(references)) != len(references):
            raise NativeImageError("invalid_reference_ids")
        if self.operation == "edit" and len(references) > MAX_REFERENCE_IMAGES:
            raise NativeImageError("edit_reference_limit")
        if self.operation == "mask_edit" and len(references) not in (0, 2):
            raise NativeImageError("mask_edit_requires_source_and_mask")
        if self.operation == "generate" and references:
            raise NativeImageError("generate_does_not_accept_references")
        object.__setattr__(self, "parameters", MappingProxyType(params))
        object.__setattr__(self, "reference_ids", references)
        object.__setattr__(self, "envelope", MappingProxyType(json.loads(document(dict(self.envelope)))))

    def outfit_prompt_receipt(self, positive: str, negative: str) -> dict:
        if self.envelope.get("tool_call_id") != DAILY_OUTFIT_CALL_ID:
            return {}
        return {"generation_prompt": {"positive": positive, "negative": negative}}

    def document(self, references: tuple[ReferenceImage, ...], offers: tuple[ReferenceOffer, ...] = ()) -> dict:
        if references and offers:
            raise NativeImageError("reference_binding_mismatch")
        metadata = tuple(value.metadata() for value in references) if references else tuple(value.metadata() for value in offers)
        if tuple(item["reference_id"] for item in metadata) != self.reference_ids:
            raise NativeImageError("reference_binding_mismatch")
        roles = tuple(reference["role"] for reference in metadata)
        if self.operation == "mask_edit" and roles and (roles.count("edit_source") != 1 or roles.count("edit_mask") != 1):
            raise NativeImageError("invalid_mask_reference_roles")
        return {"scope_key": self.scope_key, "request_id": self.request_id, "invocation_id": self.invocation_id,
                "origin_key": self.origin_key, "operation": self.operation, "prompt": self.prompt,
                "negative_prompt": self.negative_prompt, "parameters": dict(self.parameters),
                "references": list(metadata), "envelope": dict(self.envelope)}


@dataclass(frozen=True, slots=True)
class BackendResult:
    """Known outputs or a confirmed remote task; absence of either is unknown."""

    images: tuple[bytes, ...] = ()
    locator: Mapping[str, Any] = field(default_factory=dict)
    receipt: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ArtifactContent:
    metadata: Mapping[str, Any]
    data: bytes = field(repr=False)
