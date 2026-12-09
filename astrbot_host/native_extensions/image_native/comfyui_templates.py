"""Built-in native ComfyUI API workflow templates requiring zero third-party nodes.

Provides three ready-to-use workflows covering SDXL/Illustrious text-to-image,
Flux text-to-image, and native LoadImage / LoadImageMask image editing &
inpainting. Each template ships with an explicit validated mapping so beginners
can bind and run ComfyUI without hand-writing wrapper JSON.
"""

from __future__ import annotations

import copy
from typing import Any


def _sdxl_illustrious_workflow() -> dict[str, Any]:
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "illustriousXL_v10.safetensors"},
            "_meta": {"title": "加载底模 (SDXL / Illustrious / Pony)"},
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "", "clip": ["1", 1]},
            "_meta": {"title": "正面提示词"},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "lowres, bad anatomy, bad hands, worst quality, low quality", "clip": ["1", 1]},
            "_meta": {"title": "负面提示词"},
        },
        "4": {
            "class_type": "EmptyLatentImage",
            "inputs": {"width": 832, "height": 1216, "batch_size": 1},
            "_meta": {"title": "画布尺寸"},
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": 0,
                "steps": 28,
                "cfg": 5.5,
                "sampler_name": "euler_ancestral",
                "scheduler": "normal",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
            },
            "_meta": {"title": "K 采样器"},
        },
        "6": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
            "_meta": {"title": "VAE 解码"},
        },
        "7": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "companion_sdxl", "images": ["6", 0]},
            "_meta": {"title": "保存输出图"},
        },
    }


def _flux_txt2img_workflow() -> dict[str, Any]:
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": "flux1-dev.safetensors", "weight_dtype": "fp8_e4m3fn"},
            "_meta": {"title": "加载 Flux UNET"},
        },
        "2": {
            "class_type": "DualCLIPLoader",
            "inputs": {
                "clip_name1": "clip_l.safetensors",
                "clip_name2": "t5xxl_fp8_e4m3fn.safetensors",
                "type": "flux",
            },
            "_meta": {"title": "加载双文本编码器 (CLIP-L + T5)"},
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": "ae.safetensors"},
            "_meta": {"title": "加载 Flux VAE"},
        },
        "4": {
            "class_type": "CLIPTextEncodeFlux",
            "inputs": {"clip_l": "", "t5xxl": "", "guidance": 3.5, "clip": ["2", 0]},
            "_meta": {"title": "Flux 双槽正面提示词"},
        },
        "5": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["4", 0]},
            "_meta": {"title": "空负向条件"},
        },
        "6": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": 1024, "height": 1024, "batch_size": 1},
            "_meta": {"title": "16 通道画布"},
        },
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "seed": 0,
                "steps": 24,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["6", 0],
            },
            "_meta": {"title": "Flux K 采样器"},
        },
        "8": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["7", 0], "vae": ["3", 0]},
            "_meta": {"title": "VAE 解码"},
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "companion_flux", "images": ["8", 0]},
            "_meta": {"title": "保存输出图"},
        },
    }


def _native_img2img_workflow() -> dict[str, Any]:
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "illustriousXL_v10.safetensors"},
            "_meta": {"title": "加载底模"},
        },
        "2": {
            "class_type": "LoadImage",
            "inputs": {"image": "reference.png"},
            "_meta": {"title": "输入参考图"},
        },
        "3": {
            "class_type": "VAEEncode",
            "inputs": {"pixels": ["2", 0], "vae": ["1", 2]},
            "_meta": {"title": "VAE 编码"},
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "", "clip": ["1", 1]},
            "_meta": {"title": "正面提示词"},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "lowres, bad anatomy, bad hands, worst quality, low quality", "clip": ["1", 1]},
            "_meta": {"title": "负面提示词"},
        },
        "6": {
            "class_type": "KSampler",
            "inputs": {
                "seed": 0,
                "steps": 28,
                "cfg": 5.5,
                "sampler_name": "euler_ancestral",
                "scheduler": "normal",
                "denoise": 0.65,
                "model": ["1", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["3", 0],
            },
            "_meta": {"title": "图生图采样器"},
        },
        "7": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["6", 0], "vae": ["1", 2]},
            "_meta": {"title": "VAE 解码"},
        },
        "8": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "companion_edit", "images": ["7", 0]},
            "_meta": {"title": "保存输出图"},
        },
    }


def _native_inpaint_workflow() -> dict[str, Any]:
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": "illustriousXL_v10.safetensors"},
            "_meta": {"title": "加载底模"},
        },
        "2": {
            "class_type": "LoadImage",
            "inputs": {"image": "source.png"},
            "_meta": {"title": "底图输入 (原生 LoadImage)"},
        },
        "3": {
            "class_type": "LoadImageMask",
            "inputs": {"image": "mask.png", "channel": "alpha"},
            "_meta": {"title": "蒙版输入 (原生 LoadImageMask)"},
        },
        "4": {
            "class_type": "VAEEncodeForInpaint",
            "inputs": {"pixels": ["2", 0], "vae": ["1", 2], "mask": ["3", 0], "grow_mask_by": 6},
            "_meta": {"title": "局部重绘编码"},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "", "clip": ["1", 1]},
            "_meta": {"title": "正面提示词"},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "lowres, bad anatomy, bad hands, worst quality, low quality", "clip": ["1", 1]},
            "_meta": {"title": "负面提示词"},
        },
        "7": {
            "class_type": "KSampler",
            "inputs": {
                "seed": 0,
                "steps": 28,
                "cfg": 5.5,
                "sampler_name": "euler_ancestral",
                "scheduler": "normal",
                "denoise": 0.75,
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["4", 0],
            },
            "_meta": {"title": "局部重绘采样器"},
        },
        "8": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["7", 0], "vae": ["1", 2]},
            "_meta": {"title": "VAE 解码"},
        },
        "9": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": "companion_inpaint", "images": ["8", 0]},
            "_meta": {"title": "保存输出图"},
        },
    }


BUILTIN_TEMPLATE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "sdxl_illustrious",
        "name": "SDXL / Illustrious 文生图模板",
        "operation": "generate",
        "model_family": "illustrious",
        "description": "零第三方插件依赖的标准 SDXL / Illustrious / Pony 文生图工作流，默认 832×1216 竖图。",
        "workflow_builder": _sdxl_illustrious_workflow,
        "mapping": {
            "fields": {
                "positive_prompt": {"node_id": "2", "input_name": "text", "kind": "prompt", "mode": "replace", "description": "正面提示词", "format": "tags", "role": "generic"},
                "negative_prompt": {"node_id": "3", "input_name": "text", "kind": "prompt", "mode": "append", "description": "负面提示词", "format": "tags", "role": "generic"},
                "width": {"node_id": "4", "input_name": "width", "kind": "number", "mode": "replace", "description": "画布宽度", "format": "auto", "role": "generic"},
                "height": {"node_id": "4", "input_name": "height", "kind": "number", "mode": "replace", "description": "画布高度", "format": "auto", "role": "generic"},
                "seed": {"node_id": "5", "input_name": "seed", "kind": "number", "mode": "replace", "description": "随机种子", "format": "auto", "role": "generic"},
                "steps": {"node_id": "5", "input_name": "steps", "kind": "number", "mode": "preserve", "description": "采样步数", "format": "auto", "role": "generic"},
                "cfg": {"node_id": "5", "input_name": "cfg", "kind": "number", "mode": "preserve", "description": "CFG 引导系数", "format": "auto", "role": "generic"},
            },
            "output_node": "7",
        },
    },
    {
        "id": "flux_txt2img",
        "name": "Flux 双编码器文生图模板",
        "operation": "generate",
        "model_family": "flux",
        "description": "使用原生 UNETLoader + DualCLIPLoader + CLIPTextEncodeFlux（clip_l 与 t5xxl 双槽自动分配）。",
        "workflow_builder": _flux_txt2img_workflow,
        "mapping": {
            "fields": {
                "positive_prompt": {"node_id": "4", "input_name": "t5xxl", "kind": "prompt", "mode": "replace", "description": "Flux T5 主提示词", "format": "natural", "role": "generic"},
                "positive_prompt_2": {"node_id": "4", "input_name": "clip_l", "kind": "prompt", "mode": "replace", "description": "Flux CLIP-L 精简关键词", "format": "natural", "role": "generic"},
                "guidance": {"node_id": "4", "input_name": "guidance", "kind": "number", "mode": "preserve", "description": "Flux Guidance", "format": "auto", "role": "generic"},
                "width": {"node_id": "6", "input_name": "width", "kind": "number", "mode": "replace", "description": "画布宽度", "format": "auto", "role": "generic"},
                "height": {"node_id": "6", "input_name": "height", "kind": "number", "mode": "replace", "description": "画布高度", "format": "auto", "role": "generic"},
                "seed": {"node_id": "7", "input_name": "seed", "kind": "number", "mode": "replace", "description": "随机种子", "format": "auto", "role": "generic"},
                "steps": {"node_id": "7", "input_name": "steps", "kind": "number", "mode": "preserve", "description": "采样步数", "format": "auto", "role": "generic"},
            },
            "output_node": "9",
        },
    },
    {
        "id": "native_img2img",
        "name": "原生图生图 / 参考图改图模板",
        "operation": "edit",
        "model_family": "illustrious",
        "description": "使用 ComfyUI 原生 LoadImage + VAEEncode，无需安装第三方图生图节点即可改图。",
        "workflow_builder": _native_img2img_workflow,
        "mapping": {
            "fields": {
                "reference_image_1": {"node_id": "2", "input_name": "image", "kind": "image", "mode": "replace", "description": "输入参考图", "format": "auto", "role": "generic"},
                "positive_prompt": {"node_id": "4", "input_name": "text", "kind": "prompt", "mode": "replace", "description": "正面提示词", "format": "tags", "role": "generic"},
                "negative_prompt": {"node_id": "5", "input_name": "text", "kind": "prompt", "mode": "append", "description": "负面提示词", "format": "tags", "role": "generic"},
                "seed": {"node_id": "6", "input_name": "seed", "kind": "number", "mode": "replace", "description": "随机种子", "format": "auto", "role": "generic"},
                "denoise": {"node_id": "6", "input_name": "denoise", "kind": "number", "mode": "preserve", "description": "重绘幅度", "format": "auto", "role": "generic"},
            },
            "output_node": "8",
        },
    },
    {
        "id": "native_inpaint",
        "name": "原生局部重绘模板 (LoadImageMask)",
        "operation": "mask_edit",
        "model_family": "illustrious",
        "description": "使用 ComfyUI 原生 LoadImage + LoadImageMask + VAEEncodeForInpaint，告别 ETN_LoadMaskBase64 强依赖。",
        "workflow_builder": _native_inpaint_workflow,
        "mapping": {
            "fields": {
                "reference_image_1": {"node_id": "2", "input_name": "image", "kind": "image", "mode": "replace", "description": "底图输入", "format": "auto", "role": "edit_source"},
                "edit_mask": {"node_id": "3", "input_name": "image", "kind": "mask", "mode": "replace", "description": "Alpha 蒙版输入", "format": "auto", "role": "edit_mask"},
                "positive_prompt": {"node_id": "5", "input_name": "text", "kind": "prompt", "mode": "replace", "description": "正面提示词", "format": "tags", "role": "generic"},
                "negative_prompt": {"node_id": "6", "input_name": "text", "kind": "prompt", "mode": "append", "description": "负面提示词", "format": "tags", "role": "generic"},
                "seed": {"node_id": "7", "input_name": "seed", "kind": "number", "mode": "replace", "description": "随机种子", "format": "auto", "role": "generic"},
                "denoise": {"node_id": "7", "input_name": "denoise", "kind": "number", "mode": "preserve", "description": "重绘幅度", "format": "auto", "role": "generic"},
            },
            "output_node": "9",
        },
    },
)

_TEMPLATES_BY_ID = {spec["id"]: spec for spec in BUILTIN_TEMPLATE_SPECS}


def list_builtin_templates(*, operation: str | None = None) -> list[dict[str, Any]]:
    """Return catalog metadata + ready-to-apply route payloads for built-in ComfyUI templates."""
    items: list[dict[str, Any]] = []
    for spec in BUILTIN_TEMPLATE_SPECS:
        if operation and spec["operation"] != operation:
            continue
        workflow = spec["workflow_builder"]()
        items.append({
            "id": spec["id"],
            "name": spec["name"],
            "operation": spec["operation"],
            "model_family": spec["model_family"],
            "description": spec["description"],
            "node_count": len(workflow),
            "route": {
                "workflow": workflow,
                "mapping": copy.deepcopy(spec["mapping"]),
            },
        })
    return items


def get_builtin_template(template_id: str, *, checkpoint: str = "") -> dict[str, Any] | None:
    """Return a fresh copy of one built-in template route (optionally substituting checkpoint)."""
    spec = _TEMPLATES_BY_ID.get(str(template_id or "").strip())
    if spec is None:
        return None
    workflow = spec["workflow_builder"]()
    if checkpoint and isinstance(checkpoint, str):
        cleaned = checkpoint.strip()
        if cleaned:
            for node in workflow.values():
                if not isinstance(node, dict):
                    continue
                inputs = node.get("inputs")
                if not isinstance(inputs, dict):
                    continue
                if node.get("class_type") == "CheckpointLoaderSimple" and "ckpt_name" in inputs:
                    inputs["ckpt_name"] = cleaned
                elif node.get("class_type") == "UNETLoader" and "unet_name" in inputs:
                    inputs["unet_name"] = cleaned
    return {
        "id": spec["id"],
        "name": spec["name"],
        "operation": spec["operation"],
        "model_family": spec["model_family"],
        "description": spec["description"],
        "route": {
            "workflow": workflow,
            "mapping": copy.deepcopy(spec["mapping"]),
        },
    }


def default_template_for_operation(operation: str, *, model_family: str = "auto", checkpoint: str = "") -> dict[str, Any] | None:
    """Resolve the default built-in template for a ComfyUI operation slot."""
    if operation == "generate":
        template_id = "flux_txt2img" if model_family == "flux" else "sdxl_illustrious"
    elif operation == "edit":
        template_id = "native_img2img"
    elif operation == "mask_edit":
        template_id = "native_inpaint"
    else:
        return None
    return get_builtin_template(template_id, checkpoint=checkpoint)


__all__ = [
    "BUILTIN_TEMPLATE_SPECS",
    "default_template_for_operation",
    "get_builtin_template",
    "list_builtin_templates",
]
