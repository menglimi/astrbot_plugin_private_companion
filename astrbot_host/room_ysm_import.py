"""Read the portable, data-only YSM 2.6 pack exported by ysm-ai-engine."""

import base64
import io
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import zipfile
import zlib

from .native_extensions.image_native.types import NativeImageError, inspect_image
from .ysm_engine.validate import validate_pack


MAX_PACK_BYTES = 32 * 1024 * 1024
MAX_JSON_BYTES = 8 * 1024 * 1024
FACES = ("north", "south", "east", "west", "up", "down")


class PackError(ValueError):
    """A model cannot be shown in the room."""


class PublishedPackError(PackError):
    """A published YSGP model requires the original editable pack."""


def _vec(value):
    if (type(value) is not list or len(value) != 3 or
            any(type(n) not in (int, float) or not math.isfinite(n) or abs(n) > 10000 for n in value)):
        raise PackError("骨骼或体块坐标无效。")
    return value


def validate_geometry(geometry):
    for key in ("texture_width", "texture_height"):
        size = geometry["description"][key]
        if type(size) not in (int, float) or not 0 < size <= 4096:
            raise PackError("模型声明的贴图尺寸无效。")
    bones = geometry["bones"]
    if type(bones) is not list or not 1 <= len(bones) <= 512:
        raise PackError("请将模型控制在 512 根骨骼以内。")
    parents = {}
    count = 0
    for bone in bones:
        name = bone["name"]
        if not isinstance(name, str) or not name.strip() or name in parents:
            raise PackError("骨骼名称为空或重复。")
        parents[name] = bone.get("parent")
        _vec(bone.get("pivot", [0, 0, 0]))
        _vec(bone.get("rotation", [0, 0, 0]))
        cubes = bone.get("cubes", [])
        if type(cubes) is not list:
            raise PackError("骨骼缺少有效的体块列表。")
        for cube in cubes:
            count += 1
            if count > 4096:
                raise PackError("请将模型简化到 4096 个体块以内。")
            _vec(cube["origin"])
            _vec(cube.get("pivot", [0, 0, 0]))
            _vec(cube.get("rotation", [0, 0, 0]))
            size = _vec(cube["size"])
            inflate = cube.get("inflate", 0)
            if (type(inflate) not in (int, float) or not math.isfinite(inflate)
                    or abs(inflate) > 10000 or min(size) < 0 or min(size) + 2 * inflate < 0
                    or sum(length + 2 * inflate > 0 for length in size) < 2):
                raise PackError("体块尺寸无效。")
            if not isinstance(cube.get("uv"), dict) or not set(cube["uv"]).intersection(FACES):
                raise PackError("请使用 YSM 引擎的逐面 UV 导出。")
            for face in cube["uv"].values():
                for field in ("uv", "uv_size"):
                    pair = face[field]
                    if type(pair) is not list or len(pair) != 2 or not all(type(n) is int for n in pair):
                        raise PackError("贴图 UV 需要两个整数坐标。")
    if "Waist" not in parents:
        raise PackError("请使用包含 Waist 的 YSM 标准骨骼。")
    if not count:
        raise PackError("主模型没有体块。")
    for name in parents:
        ancestor, visited = name, set()
        while ancestor is not None:
            if ancestor not in parents or ancestor in visited or len(visited) > 96:
                raise PackError("骨骼父子关系异常，请修复缺失、循环或过深的嵌套。")
            visited.add(ancestor)
            ancestor = parents[ancestor]
    return geometry


def _read_archive(archive, directory):
    names = archive.namelist()
    roots = [name for name in names if name.split("/")[-1] == "ysm.json" and not name.startswith("__MACOSX/")]
    if not roots and any(name.split("/")[-1] == "TASK.md" for name in names):
        raise PackError("这是建模任务包。请先交给 Agent 建模，完成后选择 delivery/resident.zip。")
    if len(roots) != 1:
        raise PackError("请上传仅包含一份 ysm.json 的 YSM 模型 ZIP。")
    prefix = roots[0][:-len("ysm.json")]

    def read(name, limit=MAX_JSON_BYTES):
        if (not isinstance(name, str) or "\\" in name or ":" in name
                or any(part in ("", ".", "..") for part in (prefix + name).split("/"))):
            raise PackError("模型资源路径无效。")
        path = prefix + name
        if names.count(path) != 1:
            raise PackError("模型缺少清单引用的文件或存在同名文件。")
        entry = archive.getinfo(path)
        if entry.file_size > limit or entry.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            raise PackError("资源过大或压缩格式不支持，请使用普通 ZIP。")
        return archive.read(entry)

    # Only write known assets to fixed local names. Nothing from the ZIP runs.
    manifest = json.loads(read("ysm.json", 256 * 1024).decode("utf-8"))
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
        content = read(player[category][part])
        filename = category + "-" + part + ".json"
        files[category][part] = filename
        (directory / filename).write_bytes(content)
        if category == "model" and part == "main":
            models = json.loads(content.decode("utf-8"))["minecraft:geometry"]
            if len(models) != 1:
                raise PackError("请导出单个 Bedrock 1.12.0 主模型。")
            geometry = validate_geometry(models[0])
    manifest["files"] = {"player": files}
    (directory / "ysm.json").write_text(json.dumps(manifest, allow_nan=False), encoding="utf-8")
    # The upstream validator checks UV bounds and required animation names.
    # Reject non-finite metadata before serializing the browser's document.
    json.dumps(geometry, allow_nan=False)
    errors = validate_pack(directory, quiet=True)
    if errors:
        raise PackError("YSM 校验失败，请将模型交给 Agent 修正。首项错误为 " + errors[0][:160])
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
