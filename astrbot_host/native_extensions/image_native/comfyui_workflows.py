"""API workflows and persisted, constrained input mappings for native ComfyUI."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Mapping

_NAI_WEIGHT_RE = re.compile(r"(?<!\w)-?\d+(?:\.\d+)?::(?:(?!::)[^\r\n])+::")


def append_prompt_warnings(workflow: Mapping[str, Any], mapping: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Inspect non-empty ComfyUI workflow prompt nodes configured with ``mode='append'``.

    Surfaces embedded snapshot text so users immediately notice stale artist tags
    or static prefixes retained in saved ComfyUI JSON even after editing disk files.
    """
    fields = mapping.get("fields", {}) if isinstance(mapping, Mapping) else {}
    if not isinstance(fields, Mapping) or not isinstance(workflow, Mapping):
        return []
    warnings: list[dict[str, Any]] = []
    for name, spec in fields.items():
        if not isinstance(spec, Mapping):
            continue
        if spec.get("kind") != "prompt" or spec.get("mode") != "append":
            continue
        node_id = str(spec.get("node_id") or "")
        input_name = str(spec.get("input_name") or "")
        node = workflow.get(node_id)
        inputs = node.get("inputs") if isinstance(node, Mapping) else None
        raw = inputs.get(input_name) if isinstance(inputs, Mapping) else None
        if not isinstance(raw, str) or not raw.strip():
            continue
        text = raw.strip()
        preview = (text[:120] + "…") if len(text) > 120 else text
        is_negative = str(name).startswith("negative_prompt")
        nai_samples: list[str] = []
        if "::" in text:
            for match in _NAI_WEIGHT_RE.finditer(text):
                sample = match.group(0).strip()
                if sample and sample not in nai_samples:
                    nai_samples.append(sample[:90])
                    if len(nai_samples) >= 5:
                        break
        nai_hint = (
            f"；且检测到 NovelAI 权重语法（{', '.join(nai_samples[:3])}），ComfyUI 不会按 NAI 方式解析"
            if nai_samples else ""
        )
        message = (
            f"工作流内嵌快照中的 {name}（节点 {node_id}.{input_name}）使用 append 模式且保留了 "
            f"{len(text)} 字固定文本（仅修改磁盘 JSON 文件不会更新此快照），每次生图都会前置拼接：「{preview}」{nai_hint}"
        )
        warnings.append({
            "code": "comfyui_append_non_empty_embedded_text",
            "slot": str(name),
            "node_id": node_id,
            "input_name": input_name,
            "is_negative": is_negative,
            "embedded_chars": len(text),
            "embedded_preview": preview,
            "has_nai_weight_syntax": bool(nai_samples),
            "nai_weight_samples": nai_samples,
            "message": message,
        })
    return warnings


class WorkflowError(ValueError):
    pass


def fingerprint(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def api_workflow(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        value = json.loads(value.lstrip("\ufeff"))
    if isinstance(value, dict) and isinstance(value.get("prompt"), dict):
        value = value["prompt"]
    if not isinstance(value, dict) or not value or "nodes" in value:
        raise WorkflowError("请导入 ComfyUI 的 API 格式 JSON（普通画布请先导出 API 格式）")
    if len(value) > 2000 or len(json.dumps(value)) > 4 * 1024 * 1024:
        raise WorkflowError("工作流过大")
    for key, node in value.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict) or not node.get("class_type"):
            raise WorkflowError(f"节点 {key} 缺少 class_type 或 inputs")
        for field, item in node["inputs"].items():
            if isinstance(item, list) and len(item) == 2:
                if str(item[0]) not in value or type(item[1]) is not int or item[1] < 0:
                    raise WorkflowError(f"节点 {key}.{field} 的连线无效")
    return copy.deepcopy(value)


def ancestors(workflow: Mapping[str, Any], roots: list[str]) -> set[str]:
    found: set[str] = set()
    pending = list(roots)
    while pending:
        node_id = pending.pop()
        if node_id in found or node_id not in workflow:
            continue
        found.add(node_id)
        pending.extend(str(v[0]) for v in workflow[node_id]["inputs"].values() if isinstance(v, list) and len(v) == 2)
    return found


_PROMPT_NODE_CLASSES = frozenset({
    "Simple String",
    "CLIPTextEncode",
    "CLIPTextEncodeSDXL",
    "CLIPTextEncodeSDXLRefiner",
    "CLIPTextEncodeFlux",
    "CLIPTextEncodeSD3",
    "CLIPTextEncodeQwenImage",
    "PrimitiveString",
    "StringConstant",
    "StringLiteral",
    "CR Prompt Text",
    "ShowText|pysssss",
    "RgthreePowerPrompt",
    "Power Prompt (rgthree)",
    "ImpactWildcardEncode",
    "WildcardEncode",
    "Text Multiline",
    "PromptText",
})
_PROMPT_INPUT_NAMES: tuple[str, ...] = (
    "t5xxl",
    "clip_l",
    "clip_g",
    "text",
    "string",
    "text_g",
    "text_l",
    "prompt",
    "wildcard_text",
)
_IMAGE_NODE_CLASSES = frozenset({"LoadImage", "ETN_LoadImageBase64"})
_MASK_NODE_CLASSES = frozenset({"ETN_LoadMaskBase64", "LoadImageMask", "LoadImage"})
_ALLOWED_NUMBER_INPUTS = frozenset({
    "width", "height", "seed", "noise_seed", "steps", "cfg", "guidance", "denoise", "batch_size",
})
_LATENT_SIZE_NODE_CLASSES = frozenset({
    "ResolutionMaster",
    "EmptyLatentImage",
    "EmptySD3LatentImage",
    "EmptyFlux2LatentImage",
})
_SAMPLER_SEED_NODE_CLASSES = frozenset({"KSampler", "KSamplerAdvanced", "RandomNoise"})
_CONDITIONING_ROUTING_CLASSES = frozenset({
    "BasicGuider",
    "CFGGuider",
    "DualCFGGuider",
    "FluxGuidance",
    "ControlNetApply",
    "ControlNetApplyAdvanced",
    "InpaintModelConditioning",
})


def _node_uses_output_slot(workflow: Mapping[str, Any], active: set[str], node_id: str, slot_index: int) -> bool:
    for active_id in active:
        node = workflow.get(active_id)
        if not isinstance(node, Mapping):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, Mapping):
            continue
        for val in inputs.values():
            if isinstance(val, list) and len(val) >= 2 and str(val[0]) == node_id and val[1] == slot_index:
                return True
    return False


def infer_mapping(workflow: Mapping[str, Any]) -> dict[str, Any]:
    outputs = [n for n, v in workflow.items() if v["class_type"] == "SaveImage"]
    if not outputs:
        outputs = [n for n, v in workflow.items() if v["class_type"] == "PreviewImage"]
    active = ancestors(workflow, outputs)
    fields: dict[str, Any] = {}
    warnings: list[str] = []

    def add(name: str, node_id: str, field: str, kind: str = "prompt", **extra: Any) -> None:
        base, index = name, 2
        while name in fields:
            name = f"{base}_{index}"
            index += 1
        default_mode = "append" if name.startswith("negative_prompt") else "replace"
        mode = extra.pop("mode", default_mode)
        fields[name] = {"node_id": node_id, "input_name": field, "kind": kind, "mode": mode, **extra}

    prompt_roles: dict[str, str] = {}
    for node_id in active:
        node = workflow[node_id]
        cls = str(node.get("class_type") or "")
        cls_low = cls.lower()
        if "sampler" in cls_low or cls in _CONDITIONING_ROUTING_CLASSES:
            for role, input_keys in (
                ("positive", ("positive", "conditioning")),
                ("negative", ("negative",)),
            ):
                for input_key in input_keys:
                    link = node["inputs"].get(input_key)
                    if isinstance(link, list) and len(link) >= 2:
                        for source in ancestors(workflow, [str(link[0])]):
                            prompt_roles.setdefault(source, f"{role}_prompt")

    for node_id, node in workflow.items():
        if node_id not in active:
            continue
        cls, inputs = node["class_type"], node["inputs"]
        if cls == "AnimaPromptPlusClipEncode":
            for name, field in (("clothing_prompt", "clothing_tags"), ("pose_prompt", "pose_tags"),
                                ("background_prompt", "background_tags"), ("extra_prompt", "extra_prompt")):
                if field in inputs:
                    add(name, node_id, field, description=name, format="tags")
        if cls in _PROMPT_NODE_CLASSES:
            is_flux_or_sd3 = cls in {"CLIPTextEncodeFlux", "CLIPTextEncodeSD3", "CLIPTextEncodeQwenImage"}
            for field in _PROMPT_INPUT_NAMES:
                if isinstance(inputs.get(field), str):
                    role = prompt_roles.get(node_id, "positive_prompt")
                    if is_flux_or_sd3:
                        mode = "replace"
                    else:
                        mode = "append" if inputs[field].strip() and cls.startswith("CLIPTextEncode") else "replace"
                    fmt = "natural" if is_flux_or_sd3 else "auto"
                    add(role, node_id, field, mode=mode if role != "negative_prompt" else "append",
                        description=str(node.get("_meta", {}).get("title", role)), format=fmt)
        if cls == "CLIPTextEncodeFlux" and isinstance(inputs.get("guidance"), (int, float)) and not isinstance(inputs.get("guidance"), bool):
            add("guidance", node_id, "guidance", "number", mode="preserve", description="Flux Guidance")
        if cls == "FluxGuidance" and isinstance(inputs.get("guidance"), (int, float)) and not isinstance(inputs.get("guidance"), bool):
            add("guidance", node_id, "guidance", "number", mode="preserve", description="Flux Guidance")
        if cls in _IMAGE_NODE_CLASSES and isinstance(inputs.get("image"), str):
            uses_image_out = _node_uses_output_slot(workflow, active, node_id, 0)
            uses_mask_out = cls == "LoadImage" and _node_uses_output_slot(workflow, active, node_id, 1)
            if uses_image_out or not uses_mask_out:
                add(f"reference_image_{1 + sum(v['kind'] == 'image' for v in fields.values())}", node_id, "image", "image", role="generic")
            if uses_mask_out:
                add("edit_mask", node_id, "image", "mask", role="edit_mask")
        if cls == "ETN_LoadMaskBase64" and isinstance(inputs.get("mask"), str):
            add("edit_mask", node_id, "mask", "mask", role="edit_mask")
        if cls == "LoadImageMask" and isinstance(inputs.get("image"), str):
            add("edit_mask", node_id, "image", "mask", role="edit_mask")
        if cls in _SAMPLER_SEED_NODE_CLASSES:
            for field in ("seed", "noise_seed"):
                if type(inputs.get(field)) is int:
                    add("seed", node_id, field, "number")
            for field, desc in (("steps", "采样步数"), ("cfg", "CFG"), ("denoise", "重绘幅度")):
                val = inputs.get(field)
                if not isinstance(val, bool) and isinstance(val, (int, float)):
                    add(field, node_id, field, "number", mode="preserve", description=desc)
        if cls == "BasicScheduler":
            for field, desc in (("steps", "采样步数"), ("denoise", "重绘幅度")):
                val = inputs.get(field)
                if not isinstance(val, bool) and isinstance(val, (int, float)):
                    add(field, node_id, field, "number", mode="preserve", description=desc)
        if cls in _LATENT_SIZE_NODE_CLASSES:
            if not inputs.get("auto_detect", False):
                for field in ("width", "height"):
                    if type(inputs.get(field)) is int:
                        add(field, node_id, field, "number")
    if len(outputs) != 1:
        warnings.append("存在多个图片输出或没有标准图片输出，请选择最终输出节点")
    if not any(v["kind"] == "prompt" for v in fields.values()):
        warnings.append("未确定提示词入口，请使用模型分析或手动映射")
    for name in ("positive_prompt", "width", "height"):
        if f"{name}_2" in fields:
            # Dual-encoder Flux/SDXL slots on the same node are intentional, not ambiguous.
            first_node = fields.get(name, {}).get("node_id")
            second_node = fields.get(f"{name}_2", {}).get("node_id")
            if not (name == "positive_prompt" and first_node and first_node == second_node):
                warnings.append(f"存在多个 {name} 输入，请检查对应阶段")
    append_items = append_prompt_warnings(workflow, {"fields": fields})
    for item in append_items:
        if not item["is_negative"]:
            warnings.append(item["message"])
    return {
        "fields": fields,
        "output_node": outputs[0] if len(outputs) == 1 else "",
        "warnings": warnings,
        "append_warnings": append_items,
    }


def validate_mapping(workflow: Mapping[str, Any], mapping: Mapping[str, Any], definitions: Mapping[str, Any] | None = None) -> dict[str, Any]:
    fields = mapping.get("fields", {})
    output = str(mapping.get("output_node") or "")
    if not isinstance(fields, dict) or not fields or len(fields) > 100:
        raise WorkflowError("填写规则必须包含有效的 fields")
    if output not in workflow:
        raise WorkflowError("请选择有效的最终图片输出节点")
    active = ancestors(workflow, [output])
    result: dict[str, Any] = {}
    targets: set[tuple[str, str, str]] = set()
    for name, raw in fields.items():
        if not isinstance(name, str) or not name.replace("_", "").isalnum() or not isinstance(raw, dict):
            raise WorkflowError("填写规则名称或内容无效")
        node_id, field = str(raw.get("node_id", "")), str(raw.get("input_name", ""))
        if node_id not in active or field not in workflow[node_id]["inputs"]:
            raise WorkflowError(f"{name} 指向不存在或不影响输出的输入")
        kind = raw.get("kind", "prompt")
        mode = raw.get("mode", "replace")
        node_cls = workflow[node_id]["class_type"]
        # A single native LoadImage node may carry both RGB image (slot 0) and
        # alpha mask (slot 1) on its ``image`` input; every other duplicate is rejected.
        dedupe_kind = kind if (node_cls == "LoadImage" and field == "image" and kind in {"image", "mask"}) else "*"
        if (node_id, field, dedupe_kind) in targets or (
            dedupe_kind == "*" and any(t[0] == node_id and t[1] == field for t in targets)
        ):
            raise WorkflowError(f"同一个输入不能被重复映射：{node_id}.{field}")
        targets.add((node_id, field, dedupe_kind))
        if node_cls in {"ETN_LoadMaskBase64", "LoadImageMask"} and kind != "mask":
            raise WorkflowError("蒙版入口必须使用 mask 类型")
        if kind not in {"prompt", "number", "image", "mask"} or mode not in {"replace", "append", "preserve"}:
            raise WorkflowError(f"{name} 的填写类型或方式无效")
        if kind != "prompt" and mode == "append":
            raise WorkflowError("只有文本提示词允许追加")
        value = workflow[node_id]["inputs"][field]
        definition = (definitions or {}).get(node_cls, {})
        schema = {**definition.get("input", {}).get("required", {}), **definition.get("input", {}).get("optional", {})}
        field_type = schema.get(field, [None])[0]
        if kind == "number" and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise WorkflowError(f"{name} 不是可直接填写的数字输入")
        if kind == "number" and field not in _ALLOWED_NUMBER_INPUTS:
            raise WorkflowError("自动填写的数字仅支持尺寸、种子、步数、CFG、Guidance、重绘幅度与批量数")
        if kind in {"prompt", "image"} and not isinstance(value, (str, list)):
            raise WorkflowError(f"{name} 不是文本输入")
        if kind == "prompt" and definitions and field_type != "STRING":
            raise WorkflowError(f"{name} 不是节点声明的 STRING 输入")
        if kind == "prompt" and any(part in field.lower() for part in ("filename", "directory", "path", "url", "api_key", "password", "token")):
            raise WorkflowError(f"{name} 指向文件或连接设置，不能作为提示词填写")
        if kind == "image" and node_cls not in _IMAGE_NODE_CLASSES:
            raise WorkflowError("图片必须映射到 LoadImage 或 ETN_LoadImageBase64 的 image 输入")
        if kind == "image" and (field != "image" or not isinstance(value, str)):
            raise WorkflowError("图片必须映射到实际图片加载入口")
        if kind == "mask":
            valid_mask_target = (
                (node_cls == "ETN_LoadMaskBase64" and field == "mask")
                or (node_cls in {"LoadImageMask", "LoadImage"} and field == "image")
            )
            if not valid_mask_target or not isinstance(value, str) or mode != "replace":
                raise WorkflowError("蒙版必须映射到 ETN_LoadMaskBase64、LoadImageMask 或 LoadImage 并使用替换模式")
        if mode == "append" and not isinstance(value, str):
            raise WorkflowError("连线输入不能直接追加文本，请选择文本源输入或替换方式")
        result[name] = {"node_id": node_id, "input_name": field, "kind": kind, "mode": mode,
                        "description": str(raw.get("description", name))[:300],
                        "format": str(raw.get("format", "auto"))[:80],
                        "role": str(raw.get("role", "generic"))[:60]}
    if definitions and not definitions.get(workflow[output]["class_type"], {}).get("output_node"):
        raise WorkflowError("所选节点不是输出节点")
    return {"fields": result, "output_node": output}


def normalize_workflow_route(raw_route: Any) -> dict[str, Any]:
    """Accept either ``{"workflow", "mapping"}`` or a raw ComfyUI API workflow JSON dict.

    When a raw API workflow graph is provided directly, ``infer_mapping`` and
    ``validate_mapping`` automatically synthesize its mapping so beginners do
    not need to hand-author outer JSON wrappers.
    """
    if isinstance(raw_route, str):
        try:
            raw_route = json.loads(raw_route.lstrip("\ufeff"))
        except ValueError as exc:
            raise WorkflowError("工作流不是合法的 JSON 格式") from exc
    if not isinstance(raw_route, Mapping) or not raw_route:
        raise WorkflowError("工作流配置为空")
    if set(raw_route) == {"workflow", "mapping"}:
        workflow = api_workflow(raw_route["workflow"])
        mapping = raw_route["mapping"]
        if not isinstance(mapping, Mapping):
            raise WorkflowError("工作流 mapping 必须是 JSON 对象")
        return {"workflow": workflow, "mapping": copy.deepcopy(dict(mapping))}
    workflow = api_workflow(dict(raw_route))
    inferred = infer_mapping(workflow)
    validated = validate_mapping(workflow, inferred)
    return {"workflow": workflow, "mapping": validated}


def describe_workflow_nodes(workflow: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Summarize active workflow nodes for visual mapping wizards (no raw secrets/base64)."""
    nodes: list[dict[str, Any]] = []
    for node_id, node in workflow.items():
        if not isinstance(node, Mapping):
            continue
        cls = str(node.get("class_type") or "")
        title = str((node.get("_meta") or {}).get("title") or cls)[:120]
        inputs = node.get("inputs") if isinstance(node.get("inputs"), Mapping) else {}
        editable_inputs: list[dict[str, Any]] = []
        for field_name, val in inputs.items():
            if isinstance(val, list):
                continue
            if isinstance(val, bool):
                continue
            if isinstance(val, str):
                preview = "[base64/long]" if len(val) > 256 else val[:120]
                editable_inputs.append({"name": str(field_name), "type": "string", "preview": preview})
            elif isinstance(val, (int, float)):
                editable_inputs.append({"name": str(field_name), "type": "number", "preview": str(val)})
        nodes.append({
            "node_id": str(node_id),
            "class_type": cls,
            "title": title,
            "is_output_candidate": cls in {"SaveImage", "PreviewImage"},
            "inputs": editable_inputs,
        })
    return nodes


class WorkflowStore:
    def __init__(self, root: Path, entries: list[Any] | None = None):
        self.root = Path(root)
        self.entries = []
        for entry in entries or []:
            if isinstance(entry, str):
                entry = json.loads(entry) if entry.lstrip().startswith("{") else {"name": Path(entry).name, "path": entry}
            if not isinstance(entry, dict) or not entry.get("name"):
                raise WorkflowError("每个工作流应填写 API JSON 文件路径或带 name 的对象")
            self.entries.append(entry)

    def _entry(self, name: str) -> dict[str, Any] | None:
        matches = [entry for entry in self.entries if entry.get("name") == name]
        if not matches:
            matches = [entry for entry in self.entries if Path(str(entry["name"])).stem.split("+")[0] == name]
        if len(matches) > 1:
            raise WorkflowError("工作流名称不唯一，请填写完整名称")
        return matches[0] if matches else None

    def load(self, name: str) -> dict[str, Any]:
        entry = self._entry(name)
        if entry is not None:
            value = entry.get("workflow")
            if not value and entry.get("path"):
                path = Path(str(entry["path"]))
                if path.stat().st_size > 4 * 1024 * 1024:
                    raise WorkflowError("工作流过大")
                value = path.read_text(encoding="utf-8-sig")
            return api_workflow(value)
        if Path(name).name != name or "/" in name or "\\" in name:
            raise WorkflowError("工作流名称不能包含路径")
        matches = [p for p in self.root.glob("*.json") if p.name == name or p.stem == name or p.stem.split("+")[0] == name]
        if len(matches) != 1:
            raise WorkflowError("未找到工作流或名称不唯一，请填写完整名称")
        path = matches[0]
        if path.is_symlink() or path.stat().st_size > 4 * 1024 * 1024:
            raise WorkflowError("工作流文件无效或过大")
        return api_workflow(path.read_text(encoding="utf-8-sig"))

    def names(self) -> list[str]:
        return sorted(set([str(e["name"]) for e in self.entries if isinstance(e, dict) and e.get("name")] + [p.name for p in self.root.glob("*.json")]))

    def import_workflow(self, name: str, value: Any) -> str:
        if not name or Path(name).name != name or any(c in name for c in '/\\:'):
            raise WorkflowError("工作流名称无效")
        name = name if name.endswith(".json") else name + ".json"
        workflow = api_workflow(value)
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / name
        if path.exists():
            raise WorkflowError("同名工作流已存在，请使用新名称")
        path.write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
        return name

    def _mapping_path(self, name: str) -> Path:
        return self.root.parent / "comfyui_mappings" / (hashlib.sha256(name.encode()).hexdigest() + ".json")

    def mapping(self, name: str, workflow: dict[str, Any]) -> dict[str, Any]:
        manual = (self._entry(name) or {}).get("mapping")
        if manual:
            return validate_mapping(workflow, manual)
        path = self._mapping_path(name)
        if path.exists():
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("fingerprint") != fingerprint(workflow):
                raise WorkflowError("工作流已变化，请重新识别并保存填写规则")
            return validate_mapping(workflow, record["mapping"])
        return validate_mapping(workflow, infer_mapping(workflow))

    def save_mapping(self, name: str, mapping: Mapping[str, Any], expected_fingerprint: str, definitions: Mapping[str, Any] | None = None) -> dict[str, Any]:
        workflow = self.load(name)
        if fingerprint(workflow) != expected_fingerprint:
            raise WorkflowError("分析期间工作流发生变化，请重新分析")
        result = validate_mapping(workflow, mapping, definitions)
        path = self._mapping_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"fingerprint": expected_fingerprint, "mapping": result}, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
        return result


def fill_workflow(workflow: Mapping[str, Any], mapping: Mapping[str, Any], values: Mapping[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(workflow)
    for name, value in values.items():
        target = mapping["fields"].get(name)
        if target is None:
            raise WorkflowError(f"工作流没有填写项：{name}")
        if target["mode"] == "preserve":
            continue
        inputs = result[target["node_id"]]["inputs"]
        field = target["input_name"]
        if target["kind"] == "number":
            if isinstance(value, bool) or type(value) not in (int, float) or not math.isfinite(value):
                raise WorkflowError(f"{name} 必须为有限数字")
            if field not in {"cfg", "guidance", "denoise"} and type(inputs[field]) is int and type(value) is not int:
                raise WorkflowError(f"{name} 必须为整数")
        elif not isinstance(value, str) or len(value) > (24 * 1024 * 1024 if target["kind"] in {"image", "mask"} else 16000):
            raise WorkflowError(f"{name} 内容类型错误或过长")
        if target["mode"] == "append":
            original = str(inputs[field]).strip()
            value = ", ".join(dict.fromkeys(v for v in (original, value.strip()) if v))
        inputs[field] = value
    return result
