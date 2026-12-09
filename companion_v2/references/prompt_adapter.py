"""Unified deterministic prompt and parameter adapter for local diffusion backends.

Adapts prompts, weight syntax, multi-encoder slots (SDXL text_g/text_l, Flux
clip_l/t5xxl, SD3 triple-CLIP), negative-prompt policies, and sampling/aspect
parameters across SD1.5, SDXL, Illustrious, Pony, Flux, and SD3 without any
natural-language translation lexicon tables.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping

MODEL_FAMILIES: tuple[str, ...] = (
    "auto",
    "sd15",
    "sdxl",
    "illustrious",
    "pony",
    "flux",
    "sd3",
)
MODEL_FAMILY_SET: frozenset[str] = frozenset(MODEL_FAMILIES)
_ASPECT_RATIOS: tuple[str, ...] = ("1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9")


def _aspect_ratio_dimensions(
    aspect_ratio: str,
    *,
    base_width: int = 1024,
    base_height: int = 1024,
    multiple: int = 64,
    min_side: int = 512,
    max_side: int = 1920,
) -> tuple[int, int]:
    """Compute area-preserving multiple-of-N canvas dimensions without host imports."""
    if type(aspect_ratio) is not str or aspect_ratio not in _ASPECT_RATIOS:
        raise ValueError("invalid_aspect_ratio")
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
    return w_cands[0], h_cands[0]


@dataclass(frozen=True, slots=True)
class ModelFamilyPreset:
    id: str
    label: str
    description: str
    base_width: int
    base_height: int
    steps: int
    cfg_scale: float
    distilled_cfg_scale: float | None
    sampler_name: str
    scheduler: str
    quality_prefix: str
    default_negative: str
    uses_negative: bool
    weight_mode: str  # "sd" | "strip"
    prompt_style: str  # "tags" | "natural"

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "description": self.description,
            "base_width": self.base_width,
            "base_height": self.base_height,
            "steps": self.steps,
            "cfg_scale": self.cfg_scale,
            "distilled_cfg_scale": self.distilled_cfg_scale,
            "sampler_name": self.sampler_name,
            "scheduler": self.scheduler,
            "quality_prefix": self.quality_prefix,
            "default_negative": self.default_negative,
            "uses_negative": self.uses_negative,
            "weight_mode": self.weight_mode,
            "prompt_style": self.prompt_style,
        }


MODEL_FAMILY_PRESETS: dict[str, ModelFamilyPreset] = {
    "illustrious": ModelFamilyPreset(
        id="illustrious",
        label="Illustrious / NoobAI",
        description="二次元高精 SDXL 生态，推荐 Euler a + 28 步 + CFG 5.5",
        base_width=832,
        base_height=1216,
        steps=28,
        cfg_scale=5.5,
        distilled_cfg_scale=None,
        sampler_name="Euler a",
        scheduler="Automatic",
        quality_prefix="masterpiece, best quality, newest",
        default_negative="lowres, bad anatomy, bad hands, text, error, worst quality, low quality",
        uses_negative=True,
        weight_mode="sd",
        prompt_style="tags",
    ),
    "pony": ModelFamilyPreset(
        id="pony",
        label="Pony Diffusion XL",
        description="Pony V6 XL 评分起手式，推荐 Euler a + 28 步 + CFG 6.5",
        base_width=832,
        base_height=1216,
        steps=28,
        cfg_scale=6.5,
        distilled_cfg_scale=None,
        sampler_name="Euler a",
        scheduler="Automatic",
        quality_prefix="score_9, score_8_up, score_7_up",
        default_negative="score_6, score_5, score_4, worst quality, low quality",
        uses_negative=True,
        weight_mode="sd",
        prompt_style="tags",
    ),
    "sdxl": ModelFamilyPreset(
        id="sdxl",
        label="SDXL 通用",
        description="标准 SDXL 1024px 底模，推荐 DPM++ 2M Karras + 28 步 + CFG 6.5",
        base_width=1024,
        base_height=1024,
        steps=28,
        cfg_scale=6.5,
        distilled_cfg_scale=None,
        sampler_name="DPM++ 2M",
        scheduler="Karras",
        quality_prefix="masterpiece, best quality",
        default_negative="lowres, worst quality, low quality, blurry",
        uses_negative=True,
        weight_mode="sd",
        prompt_style="tags",
    ),
    "flux": ModelFamilyPreset(
        id="flux",
        label="Flux (Dev / Forge)",
        description="自然语言底模，CFG 1.0 + Distilled CFG 3.5 + 自动忽略负向词",
        base_width=1024,
        base_height=1024,
        steps=24,
        cfg_scale=1.0,
        distilled_cfg_scale=3.5,
        sampler_name="Euler",
        scheduler="Simple",
        quality_prefix="",
        default_negative="",
        uses_negative=False,
        weight_mode="strip",
        prompt_style="natural",
    ),
    "sd3": ModelFamilyPreset(
        id="sd3",
        label="SD 3 / 3.5",
        description="三编码器自然语言底模，推荐 Euler + SGM Uniform + CFG 5.0",
        base_width=1024,
        base_height=1024,
        steps=28,
        cfg_scale=5.0,
        distilled_cfg_scale=None,
        sampler_name="Euler",
        scheduler="SGM Uniform",
        quality_prefix="",
        default_negative="blurry, low quality, distorted",
        uses_negative=True,
        weight_mode="strip",
        prompt_style="natural",
    ),
    "sd15": ModelFamilyPreset(
        id="sd15",
        label="SD 1.5",
        description="经典 512px 底模，推荐 DPM++ 2M Karras + 28 步 + CFG 7.0",
        base_width=512,
        base_height=768,
        steps=28,
        cfg_scale=7.0,
        distilled_cfg_scale=None,
        sampler_name="DPM++ 2M",
        scheduler="Karras",
        quality_prefix="masterpiece, best quality",
        default_negative="lowres, bad anatomy, bad hands, worst quality, low quality",
        uses_negative=True,
        weight_mode="sd",
        prompt_style="tags",
    ),
}

# Canonical order exposed in WebUI one-click preset bars (4 main families + extras).
WEBUI_PRESET_ORDER: tuple[str, ...] = ("illustrious", "pony", "sdxl", "flux")


@dataclass(frozen=True, slots=True)
class AdaptedPrompt:
    family: str
    positive: str
    negative: str
    clip_l: str
    t5xxl: str
    suppressed_negative: bool = False


_NAI_WEIGHT_RE = re.compile(r"(?<!\w)(-?\d+(?:\.\d+)?)::((?:(?!::)[^\r\n])+?)::")
_SD_WEIGHT_GROUP_RE = re.compile(r"(?<!\\)\(((?:[^()\\]|\\.)+?):(-?\d+(?:\.\d+)?)(?<!\\)\)")
_SD_PAREN_GROUP_RE = re.compile(r"(?<!\\)\(((?:[^()\\]|\\.)+?)(?<!\\)\)")
_SD_BRACKET_GROUP_RE = re.compile(r"(?<!\\)\[((?:[^\[\]\\]|\\.)+?)(?<!\\)\]")

_FLUX_NODE_CLASSES = frozenset({
    "CLIPTextEncodeFlux",
    "FluxGuidance",
    "ModelSamplingFlux",
    "EmptyFlux2LatentImage",
    "PuLIDFluxInsightFaceLoader",
    "FluxKontextImageScale",
})
_SD3_NODE_CLASSES = frozenset({
    "CLIPTextEncodeSD3",
    "TripleCLIPLoader",
    "ModelSamplingSD3",
})
_SDXL_NODE_CLASSES = frozenset({
    "CLIPTextEncodeSDXL",
    "CLIPTextEncodeSDXLRefiner",
})


def normalize_model_family(value: Any, *, default: str = "auto") -> str:
    if not isinstance(value, str):
        return default
    cleaned = value.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "sd_15": "sd15",
        "sd1.5": "sd15",
        "sdxl_illustrious": "illustrious",
        "noobai": "illustrious",
        "noob": "illustrious",
        "ponyxl": "pony",
        "flux_natural": "flux",
        "flux1": "flux",
        "sd35": "sd3",
        "sd3.5": "sd3",
    }
    cleaned = aliases.get(cleaned, cleaned)
    return cleaned if cleaned in MODEL_FAMILY_SET else default


def _classify_checkpoint_hint(text: str) -> str:
    low = str(text or "").strip().lower()
    if not low:
        return ""
    if any(tok in low for tok in ("flux", "chroma")):
        return "flux"
    if any(tok in low for tok in ("sd3.5", "sd3_5", "sd35", "sd3_", "sd3-", "sd3.")):
        return "sd3"
    if "pony" in low:
        return "pony"
    if any(tok in low for tok in ("illustrious", "noobai", "noob_ai", "noob-ai", "wai_", "wai-", "wai_nsfw")):
        return "illustrious"
    if any(tok in low for tok in ("sdxl", "_xl", "-xl", "animagine", "kohaku-xl", "xl_")):
        return "sdxl"
    if any(tok in low for tok in ("sd15", "sd1.5", "v1-5", "v1_5", "sd-1-5")):
        return "sd15"
    return ""


def detect_model_family(
    *,
    configured_family: str = "auto",
    workflow: Mapping[str, Any] | None = None,
    checkpoint: str = "",
    parameters: Mapping[str, Any] | None = None,
) -> str:
    """Resolve the active local model family from explicit setting, graph, or checkpoint."""
    explicit = normalize_model_family(configured_family, default="auto")
    if explicit != "auto":
        return explicit

    if checkpoint:
        detected = _classify_checkpoint_hint(checkpoint)
        if detected:
            return detected

    if isinstance(parameters, Mapping):
        overrides = parameters.get("override_settings")
        if isinstance(overrides, Mapping):
            ckpt = str(overrides.get("sd_model_checkpoint") or "")
            detected = _classify_checkpoint_hint(ckpt)
            if detected:
                return detected
        if parameters.get("distilled_cfg_scale") is not None:
            return "flux"

    if isinstance(workflow, Mapping):
        graph = workflow.get("workflow") if isinstance(workflow.get("workflow"), Mapping) else workflow
        if isinstance(graph, Mapping):
            saw_sdxl = False
            saw_sd3_latent = False
            for node in graph.values():
                if not isinstance(node, Mapping):
                    continue
                cls = str(node.get("class_type") or "").strip()
                if cls in _FLUX_NODE_CLASSES or "flux" in cls.lower():
                    return "flux"
                if cls in _SD3_NODE_CLASSES:
                    return "sd3"
                if cls == "EmptySD3LatentImage":
                    saw_sd3_latent = True
                if cls in _SDXL_NODE_CLASSES:
                    saw_sdxl = True
                inputs = node.get("inputs")
                if not isinstance(inputs, Mapping):
                    continue
                for key, val in inputs.items():
                    if not isinstance(val, str) or not val.strip():
                        continue
                    k_low = str(key).lower()
                    if any(tok in k_low for tok in ("ckpt", "unet", "model", "checkpoint", "diffusion", "clip")):
                        detected = _classify_checkpoint_hint(val)
                        if detected:
                            return detected
            if saw_sd3_latent:
                return "sd3"
            if saw_sdxl:
                return "sdxl"

    return "sdxl"


def _format_weight(value: float) -> str:
    clamped = max(0.1, min(2.0, value))
    rendered = f"{clamped:.2f}".rstrip("0").rstrip(".")
    return rendered or "1"


def _clean_prompt_separators(text: str) -> str:
    parts = [part.strip() for part in re.split(r"\s*,\s*", str(text or ""))]
    cleaned = [part for part in parts if part]
    return ", ".join(cleaned)


def convert_weight_syntax(text: str, *, mode: str = "sd") -> tuple[str, list[str]]:
    """Convert NovelAI/SD weight markers deterministically.

    Returns ``(converted_text, extracted_negative_terms)``.
    - ``mode="sd"`` converts NAI ``w::tag::`` to ``(tag:w)`` and extracts
      negative-weighted ``-w::tag::`` expressions.
    - ``mode="strip"`` removes both NAI ``w::tag::`` and SD ``(tag:w)`` /
      ``((tag))`` / ``[tag]`` wrappers cleanly for Flux / SD3 encoders.
    """
    if not isinstance(text, str) or not text.strip():
        return "", []
    extracted_negatives: list[str] = []

    def _replace_nai(match: re.Match[str]) -> str:
        raw_w, body = match.group(1), match.group(2).strip()
        if not body:
            return ""
        try:
            weight = float(raw_w)
        except ValueError:
            return body
        if not math.isfinite(weight):
            return body
        if weight < 0:
            extracted_negatives.append(body)
            return ""
        if mode == "strip":
            return body
        if abs(weight - 1.0) < 1e-3:
            return body
        return f"({body}:{_format_weight(weight)})"

    result = _NAI_WEIGHT_RE.sub(_replace_nai, text)

    if mode == "strip":
        # Iteratively unwrap nested SD emphasis markers while preserving escaped brackets.
        for _ in range(6):
            prev = result
            result = _SD_WEIGHT_GROUP_RE.sub(r"\1", result)
            result = _SD_PAREN_GROUP_RE.sub(r"\1", result)
            result = _SD_BRACKET_GROUP_RE.sub(r"\1", result)
            if result == prev:
                break

    result = re.sub(r"\s{2,}", " ", result)
    result = re.sub(r"(?:\s*,\s*){2,}", ", ", result).strip(" ,")
    return result, extracted_negatives


def _merge_clauses(*chunks: str) -> str:
    seen: set[str] = set()
    ordered: list[str] = []
    for chunk in chunks:
        if not isinstance(chunk, str) or not chunk.strip():
            continue
        for raw_part in chunk.split(","):
            part = raw_part.strip()
            if not part:
                continue
            key = part.casefold()
            if key in seen:
                continue
            seen.add(key)
            ordered.append(part)
    return ", ".join(ordered)


def condense_for_clip_l(text: str, *, max_chars: int = 220) -> str:
    """Create a concise CLIP-L-friendly phrase list from a full prompt.

    Purely structural clause packing (no lexicon): keeps lead visual phrases
    deduplicated within CLIP-L's ~77-token window without mid-word cuts.
    """
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    segments = [seg.strip() for seg in re.split(r"[,;.\n]+", cleaned) if seg.strip()]
    seen: set[str] = set()
    chosen: list[str] = []
    total = 0
    for seg in segments:
        norm = seg.casefold()
        if norm in seen:
            continue
        addition = len(seg) + (2 if chosen else 0)
        if chosen and total + addition > max_chars:
            break
        if not chosen and len(seg) > max_chars:
            clipped = seg[:max_chars].rsplit(" ", 1)[0].strip()
            chosen.append(clipped or seg[:max_chars].strip())
            break
        seen.add(norm)
        chosen.append(seg)
        total += addition
    return ", ".join(chosen)


class PromptAdapter:
    """Stateless adapter transforming prompts & parameters for local model families."""

    @staticmethod
    def preset(family: str) -> ModelFamilyPreset:
        normalized = normalize_model_family(family, default="sdxl")
        if normalized == "auto":
            normalized = "sdxl"
        return MODEL_FAMILY_PRESETS[normalized]

    @classmethod
    def adapt_prompts(
        cls,
        positive: str,
        negative: str = "",
        *,
        family: str = "auto",
        workflow: Mapping[str, Any] | None = None,
        checkpoint: str = "",
        parameters: Mapping[str, Any] | None = None,
        apply_quality_preset: bool = False,
        preserve_negative_for_flux: bool = False,
    ) -> AdaptedPrompt:
        resolved = detect_model_family(
            configured_family=family,
            workflow=workflow,
            checkpoint=checkpoint,
            parameters=parameters,
        )
        preset = cls.preset(resolved)

        pos_converted, extracted_neg = convert_weight_syntax(positive, mode=preset.weight_mode)
        neg_converted, _ = convert_weight_syntax(negative, mode=preset.weight_mode)

        if apply_quality_preset and preset.quality_prefix:
            pos_final = _merge_clauses(preset.quality_prefix, pos_converted)
        else:
            pos_final = pos_converted

        suppressed_negative = False
        if not preset.uses_negative and not preserve_negative_for_flux:
            neg_final = ""
            suppressed_negative = bool(str(negative or "").strip() or extracted_neg)
        else:
            neg_parts = [neg_converted, *extracted_neg]
            if apply_quality_preset and preset.default_negative:
                neg_parts.insert(0, preset.default_negative)
            neg_final = _merge_clauses(*neg_parts)

        clip_l = condense_for_clip_l(pos_final) if resolved in {"flux", "sd3"} else pos_final
        t5xxl = pos_final
        return AdaptedPrompt(
            family=resolved,
            positive=pos_final,
            negative=neg_final,
            clip_l=clip_l,
            t5xxl=t5xxl,
            suppressed_negative=suppressed_negative,
        )

    @classmethod
    def adapt_comfyui_prompt_slots(
        cls,
        mapping: Mapping[str, Any],
        workflow: Mapping[str, Any],
        adapted: AdaptedPrompt,
    ) -> dict[str, str]:
        """Distribute adapted positive/negative text across all mapped ComfyUI prompt slots."""
        fields = mapping.get("fields", {}) if isinstance(mapping, Mapping) else {}
        if not isinstance(fields, Mapping):
            return {}
        slot_values: dict[str, str] = {}
        for name, spec in fields.items():
            if not isinstance(spec, Mapping):
                continue
            if spec.get("kind") != "prompt" or spec.get("mode") == "preserve":
                continue
            node_id = str(spec.get("node_id") or "")
            input_name = str(spec.get("input_name") or "").lower()
            node = workflow.get(node_id) if isinstance(workflow, Mapping) else None
            cls_name = str(node.get("class_type") or "") if isinstance(node, Mapping) else ""

            is_negative = str(name).startswith("negative_prompt")
            if is_negative:
                slot_values[str(name)] = adapted.negative
                continue
            if not str(name).startswith("positive_prompt"):
                # Specialized semantic slots (e.g. Anima clothing_prompt) are left for caller/workflow.
                continue

            if input_name in {"clip_l", "clip_g"} and cls_name in {"CLIPTextEncodeFlux", "CLIPTextEncodeSD3"}:
                slot_values[str(name)] = adapted.clip_l
            elif input_name == "t5xxl":
                slot_values[str(name)] = adapted.t5xxl
            else:
                # Handles standard text, SDXL text_g + text_l, etc.
                slot_values[str(name)] = adapted.positive
        return slot_values

    @classmethod
    def adapt_parameters(
        cls,
        parameters: Mapping[str, Any],
        *,
        backend: str,
        family: str = "auto",
        workflow: Mapping[str, Any] | None = None,
        checkpoint: str = "",
        aspect_ratio: str | None = None,
    ) -> dict[str, Any]:
        """Normalize sampling/guidance/aspect parameters for ComfyUI or SD WebUI/Forge."""
        resolved = detect_model_family(
            configured_family=family,
            workflow=workflow,
            checkpoint=checkpoint,
            parameters=parameters,
        )
        preset = cls.preset(resolved)
        result = dict(parameters)

        if backend == "comfyui":
            if "cfg_scale" in result and "cfg" not in result:
                result["cfg"] = result.pop("cfg_scale")
            if "distilled_cfg_scale" in result and "guidance" not in result:
                result["guidance"] = result.pop("distilled_cfg_scale")
            if "denoising_strength" in result and "denoise" not in result:
                result["denoise"] = result.pop("denoising_strength")
        elif backend == "sd_webui":
            if "cfg" in result and "cfg_scale" not in result:
                result["cfg_scale"] = result.pop("cfg")
            if "guidance" in result and "distilled_cfg_scale" not in result:
                result["distilled_cfg_scale"] = result.pop("guidance")
            if "denoise" in result and "denoising_strength" not in result:
                result["denoising_strength"] = result.pop("denoise")
            if resolved == "flux" and "distilled_cfg_scale" not in result:
                result["distilled_cfg_scale"] = preset.distilled_cfg_scale or 3.5

        if aspect_ratio and "width" not in result and "height" not in result:
            w, h = _aspect_ratio_dimensions(
                aspect_ratio,
                base_width=preset.base_width,
                base_height=preset.base_height,
            )
            result["width"] = w
            result["height"] = h

        return result


__all__ = [
    "AdaptedPrompt",
    "MODEL_FAMILIES",
    "MODEL_FAMILY_PRESETS",
    "MODEL_FAMILY_SET",
    "ModelFamilyPreset",
    "PromptAdapter",
    "WEBUI_PRESET_ORDER",
    "condense_for_clip_l",
    "convert_weight_syntax",
    "detect_model_family",
    "normalize_model_family",
]
