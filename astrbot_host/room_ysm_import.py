"""Read the portable, data-only YSM 2.6 pack exported by ysm-ai-engine."""

import base64
from collections import Counter
import io
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile
import zlib

from .native_extensions.image_native.types import NativeImageError, inspect_image
from .ysm_engine.validate import sanitize_host_paths, validate_pack


MAX_PACK_BYTES = 32 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
# Generous total uncompressed ceiling aligned with page_api's 96 MiB document cap
# (exceeds the 64.25 MiB sum of 32 MiB PNG + 4x8 MiB JSON + 256 KiB manifest so
# legitimate large packs are never falsely rejected, while still stopping GB bombs).
MAX_TOTAL_UNCOMPRESSED_BYTES = 96 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 4096
READ_CHUNK_BYTES = 64 * 1024
FACES = ("north", "south", "east", "west", "up", "down")


class PackError(ValueError):
    """A model cannot be shown in the room."""


class PublishedPackError(PackError):
    """A published YSGP model requires the original editable pack."""


def _reject_non_finite(token):
    raise ValueError(f"non-finite JSON constant: {token}")


def sanitize_pack_error_text(message, directory=None):
    """Strip host filesystem and temporary directory paths from user-facing errors."""
    return sanitize_host_paths(message, directory)


def _parse_pack_json(content, rel_name):
    if content.startswith(b"\xef\xbb\xbf"):
        raise PackError(f"{rel_name} 包含 UTF-8 BOM，请改用无 BOM 的 UTF-8 保存。")
    try:
        parsed = json.loads(content.decode("utf-8"), parse_constant=_reject_non_finite)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as exc:
        raise PackError(f"{rel_name} 不是有效的 JSON，请修正后重新打包。") from exc
    if not isinstance(parsed, dict):
        raise PackError(f"{rel_name} 的根节点必须是 JSON 对象。")
    return parsed


def _vec(value):
    if (type(value) is not list or len(value) != 3 or
            any(type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 10000 for n in value)):
        raise PackError("骨骼或体块坐标无效。")
    return value


def validate_geometry(geometry):
    if not isinstance(geometry, dict):
        raise PackError("主模型结构无效。")
    description = geometry.get("description")
    if not isinstance(description, dict):
        raise PackError("模型缺少贴图尺寸描述。")
    for key in ("texture_width", "texture_height"):
        size = description.get(key)
        if type(size) not in (int, float) or not 0 < size <= 4096:
            raise PackError("模型声明的贴图尺寸无效。")
    bones = geometry.get("bones")
    if type(bones) is not list or not 1 <= len(bones) <= 512:
        raise PackError("请将模型控制在 512 根骨骼以内。")
    parents = {}
    count = 0
    for bone in bones:
        if not isinstance(bone, dict):
            raise PackError("骨骼定义无效。")
        name = bone.get("name")
        if not isinstance(name, str) or not name.strip() or name in parents:
            raise PackError("骨骼名称为空或重复。")
        parents[name] = bone.get("parent")
        _vec(bone.get("pivot", [0, 0, 0]))
        _vec(bone.get("rotation", [0, 0, 0]))
        cubes = bone.get("cubes", [])
        if type(cubes) is not list:
            raise PackError("骨骼缺少有效的体块列表。")
        for cube in cubes:
            if not isinstance(cube, dict):
                raise PackError("体块定义无效。")
            count += 1
            if count > 4096:
                raise PackError("请将模型简化到 4096 个体块以内。")
            _vec(cube.get("origin"))
            _vec(cube.get("pivot", [0, 0, 0]))
            _vec(cube.get("rotation", [0, 0, 0]))
            size = _vec(cube.get("size"))
            inflate = cube.get("inflate", 0)
            if (type(inflate) not in (int, float) or not math.isfinite(inflate)
                    or abs(inflate) > 10000 or min(size) < 0 or min(size) + 2 * inflate < 0
                    or sum(length + 2 * inflate > 0 for length in size) < 2):
                raise PackError("体块尺寸无效。")
            if not isinstance(cube.get("uv"), dict) or not set(cube["uv"]).intersection(FACES):
                raise PackError("请使用 YSM 引擎的逐面 UV 导出。")
            for face in cube["uv"].values():
                if not isinstance(face, dict):
                    raise PackError("贴图 UV 定义无效。")
                for field in ("uv", "uv_size"):
                    pair = face.get(field)
                    if type(pair) is not list or len(pair) != 2 or not all(type(n) is int for n in pair):
                        raise PackError("贴图 UV 需要两个整数坐标。")
    if "Waist" not in parents:
        raise PackError("请使用包含 Waist 的 YSM 标准骨骼。")
    if not count:
        raise PackError("主模型没有体块。")
    for name in parents:
        ancestor, visited = name, set()
        while ancestor is not None:
            if not isinstance(ancestor, str) or ancestor not in parents or ancestor in visited or len(visited) > 96:
                raise PackError("骨骼父子关系异常，请修复缺失、循环或过深的嵌套。")
            visited.add(ancestor)
            ancestor = parents[ancestor]
    return geometry


def _read_archive(archive, directory):
    names = archive.namelist()
    if len(names) > MAX_ARCHIVE_ENTRIES:
        raise PackError("压缩包内文件过多，请仅保留 YSM 模型所需资源。")
    entry_counts = Counter(names)
    roots = [name for name in names if name.split("/")[-1] == "ysm.json" and not name.startswith("__MACOSX/")]
    if not roots and any(name.split("/")[-1] == "TASK.md" for name in names):
        raise PackError("这是建模任务包。请先交给 Agent 建模，完成后选择 delivery/resident.zip。")
    if len(roots) != 1:
        raise PackError("请上传仅包含一份 ysm.json 的 YSM 模型 ZIP。")
    prefix = roots[0][:-len("ysm.json")]
    total_uncompressed = 0

    def read(name, limit=MAX_JSON_BYTES):
        nonlocal total_uncompressed
        if not isinstance(name, str):
            raise PackError("模型资源路径无效。")
        path = prefix + name
        if ("\\" in path or ":" in path or "\x00" in path
                or any(part in ("", ".", "..") for part in path.split("/"))):
            raise PackError("模型资源路径无效。")
        if entry_counts.get(path, 0) != 1:
            raise PackError("模型缺少清单引用的文件或存在同名文件。")
        entry = archive.getinfo(path)
        if entry.flag_bits & 0x1:
            raise PackError("无法解析加密压缩包，请使用未加密的普通 YSM 2.6 ZIP。")
        if entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            raise PackError("资源过大或压缩格式不支持，请使用普通 ZIP。")
        remaining_total = MAX_TOTAL_UNCOMPRESSED_BYTES - total_uncompressed
        if remaining_total < 0:
            raise PackError("模型包解压后总大小超出限制，请精简贴图或模型文件。")
        effective_limit = min(limit, remaining_total)
        chunks = []
        read_bytes = 0
        with archive.open(entry) as stream:
            while True:
                to_read = min(READ_CHUNK_BYTES, effective_limit - read_bytes + 1)
                chunk = stream.read(to_read)
                if not chunk:
                    break
                read_bytes += len(chunk)
                if read_bytes > limit:
                    raise PackError("资源过大或压缩格式不支持，请使用普通 ZIP。")
                if total_uncompressed + read_bytes > MAX_TOTAL_UNCOMPRESSED_BYTES:
                    raise PackError("模型包解压后总大小超出限制，请精简贴图或模型文件。")
                chunks.append(chunk)
        total_uncompressed += read_bytes
        return b"".join(chunks)

    # Only write known assets to fixed local names. Nothing from the ZIP runs.
    manifest = _parse_pack_json(read("ysm.json", 256 * 1024), "ysm.json")
    player = manifest["files"]["player"]
    texture = player["texture"][0]
    raw = read(texture["uv"] if isinstance(texture, dict) else texture, MAX_PACK_BYTES)
    image = inspect_image(raw, max_pixels=4096 ** 2)
    if image["media_type"] != "image/png" or image["frame_count"] != 1 or max(image["width"], image["height"]) > 4096:
        raise PackError("模型需要一张不超过 4096 像素的静态 PNG 贴图。")
    (directory / "texture.png").write_bytes(raw)
    geometry = None
    files = {"model": {}, "animation": {}, "texture": ["texture.png"]}
    for category, part in (("model", "main"), ("model", "arm"), ("animation", "main"), ("animation", "arm")):
        if category == "animation" and part == "arm" and part not in player[category]:
            continue
        rel_name = player[category][part]
        content = read(rel_name)
        parsed = _parse_pack_json(content, rel_name)
        filename = category + "-" + part + ".json"
        files[category][part] = filename
        if category == "model" and part == "main":
            models = parsed.get("minecraft:geometry")
            if not isinstance(models, list) or len(models) != 1:
                raise PackError("请导出单个 Bedrock 1.12.0 主模型。")
            geometry = validate_geometry(models[0])
        elif category == "model" and part == "arm":
            arm_models = parsed.get("minecraft:geometry")
            if not isinstance(arm_models, list) or not arm_models or not isinstance(arm_models[0], dict):
                raise PackError(f"{rel_name} 缺少有效的 minecraft:geometry。")
        elif category == "animation":
            animations = parsed.get("animations")
            if not isinstance(animations, dict):
                raise PackError(f"{rel_name} 缺少有效的 animations 对象。")
            for anim_name, anim_cfg in animations.items():
                safe_anim = str(anim_name)[:80]
                if not isinstance(anim_cfg, dict):
                    raise PackError(f"{rel_name} 中的动作 {safe_anim} 定义无效。")
                if "bones" in anim_cfg and not isinstance(anim_cfg["bones"], dict):
                    raise PackError(f"{rel_name} 中的动作 {safe_anim} 缺少有效的 bones 对象。")
        (directory / filename).write_bytes(content)
    manifest["files"] = {"player": files}
    (directory / "ysm.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
    # The upstream validator checks UV bounds and required animation names.
    # Reject non-finite metadata before serializing the browser's document.
    json.dumps(geometry, allow_nan=False)
    errors = validate_pack(directory, quiet=True)
    if errors:
        clean_error = sanitize_pack_error_text(errors[0], directory)
        raise PackError("YSM 校验失败，请将模型交给 Agent 修正。首项错误为 " + clean_error[:160])
    return {"format": "cottage.ysm.v1", "name": manifest["metadata"]["name"].strip()[:60], "geometry": geometry,
            "atlas": "data:image/png;base64," + base64.b64encode(raw).decode("ascii")}


def import_resident(encoded):
    if type(encoded) is not str or len(encoded) > (MAX_PACK_BYTES + 2) // 3 * 4:
        raise PackError("请选择 32 MiB 以内的 YSM ZIP。")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_PACK_BYTES:
            raise PackError("请选择 32 MiB 以内的 YSM ZIP。")
        if raw.removeprefix(b"\xef\xbb\xbf").startswith(b"YSGP"):
            raise PublishedPackError("检测到 YSGP 发布版 .ysm。请向作者获取包含 ysm.json、模型、贴图和动作的源 ZIP。")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive, TemporaryDirectory(prefix="companion-ysm-import-") as tmp:
            return _read_archive(archive, Path(tmp))
    except PackError:
        raise
    except (zipfile.BadZipFile, zlib.error, NativeImageError, RuntimeError, TypeError, ValueError,
            AttributeError, KeyError, IndexError, OverflowError, EOFError) as exc:
        raise PackError("无法解析模型，请使用通过 ysm-validate 的未加密 YSM 2.6 ZIP。") from exc
