"""Download and store versioned Cottage modules outside the plugin installation."""

import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import time
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import aiohttp

from companion_v2.execution.models import TaskError, digest


REPOSITORY = "menglimi/astrbot_plugin_private_companion_modules"
REQUIRED_FILES = {
    "role-animation-studio": {
        "studio.html", "studio/editor.css", "studio/library.css", "studio/room.webp",
        "studio/assets.js", "studio/editor.js", "studio/sheets.js", "studio/tasks.js",
        "studio/modules.js", "studio/library.js", "studio/vendor/lucide.min.js",
        "studio/pngjs.js", "studio/jszip.min.js",
    },
    "misans-fonts": {"MiSans-Regular.woff2", "MiSans-Demibold.woff2", "MiSans-license.pdf"},
}
MAX_MODULE_BYTES = 64 * 1024 * 1024
MAX_MANIFEST_BYTES = 128 * 1024


def _validate(condition):
    if not condition:
        raise TaskError("module_invalid", "模块清单或文件校验失败")


def _version(value):
    _validate(isinstance(value, str) and re.fullmatch(r"[0-9]{1,8}\.[0-9]{1,8}\.[0-9]{1,8}", value))
    return tuple(map(int, value.split(".")))


def _metadata(entry, module_id):
    _validate(isinstance(entry, dict) and entry.get("id") == module_id)
    _version(entry.get("version"))
    size = entry.get("total_size")
    _validate(type(size) is int and 0 < size <= MAX_MODULE_BYTES)
    return {"version": entry["version"], "total_size": size}


def _manifest(raw, module_id):
    manifest = json.loads(raw)
    _metadata(manifest, module_id)
    files = manifest.get("files")
    _validate(manifest.get("schema") == 1 and isinstance(files, list) and 0 < len(files) <= 128)
    paths = set()
    total = 0
    for file in files:
        _validate(isinstance(file, dict))
        path, size, checksum = file.get("path"), file.get("size"), file.get("sha256")
        _validate(isinstance(path, str) and len(path) <= 180 and path not in paths
                  and re.fullmatch(r"(?:[a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-][a-zA-Z0-9_.-]*", path)
                  and path != "manifest.json")
        _validate(type(size) is int and size > 0 and isinstance(checksum, str)
                  and re.fullmatch(r"[0-9a-f]{64}", checksum))
        paths.add(path)
        total += size
    _validate(total == manifest["total_size"] and REQUIRED_FILES[module_id] <= paths)
    return manifest


async def _fetch(session, tag, path, limit, checksum=None):
    urls = (
        f"https://raw.githubusercontent.com/{REPOSITORY}/{tag}/{path}",
        f"https://cdn.jsdelivr.net/gh/{REPOSITORY}@{tag}/{path}",
    )
    invalid = False
    for url in urls:
        try:
            async with session.get(url, allow_redirects=False) as response:
                if response.status != 200:
                    continue
                payload = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    payload.extend(chunk)
                    if len(payload) > limit:
                        break
                if len(payload) > limit or (checksum and (
                        len(payload) != limit or hashlib.sha256(payload).hexdigest() != checksum)):
                    invalid = True
                    continue
                return bytes(payload)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            continue
    _validate(not invalid)
    raise TaskError("module_unreachable", "模块仓库暂时无法连接")


async def _catalog(session):
    raw = await _fetch(session, "main", f"catalog.json?cache_bust={time.time_ns()}", MAX_MANIFEST_BYTES)
    catalog = json.loads(raw)
    _validate(isinstance(catalog, dict) and catalog.get("schema") == 1
              and isinstance(catalog.get("modules"), list))
    result = {}
    for entry in catalog["modules"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or entry["id"] not in REQUIRED_FILES:
            continue
        module_id = entry["id"]
        info = _metadata(entry, module_id)
        _validate(module_id not in result and entry.get("tag") == f"{module_id}-v{info['version']}"
                  and entry.get("manifest") == f"modules/{module_id}/manifest.json")
        result[module_id] = info
    _validate(result)
    return result


def _read(path, module_id, *, content=False):
    try:
        with ZipFile(path) as archive:
            _validate(archive.getinfo("manifest.json").file_size <= MAX_MANIFEST_BYTES)
            manifest = _manifest(archive.read("manifest.json"), module_id)
            result = _metadata(manifest, module_id)
            files = {}
            for item in manifest["files"]:
                name = item["path"]
                _validate(archive.getinfo(name).file_size == item["size"])
                if not content or name.endswith((".txt", ".pdf")):
                    continue
                data = archive.read(name)
                _validate(hashlib.sha256(data).hexdigest() == item["sha256"])
                if name.endswith((".woff2", ".webp")):
                    files[name] = base64.b64encode(data).decode("ascii")
                else:
                    files[name] = data.decode("utf-8")
            if content:
                result["files"] = files
            return result
    except FileNotFoundError:
        return None
    except (BadZipFile, KeyError, ValueError, TaskError):
        return {"damaged": True}


def _replace(path, raw, files, payloads):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with ZipFile(temporary, "x") as archive:
            archive.writestr("manifest.json", raw)
            for file, payload in zip(files, payloads):
                if file["path"].endswith((".js", ".html", ".css")):
                    payload.decode("utf-8")
                archive.writestr(file["path"], payload)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class CottageModules:
    def __init__(self):
        self._locks = {module_id: asyncio.Lock() for module_id in REQUIRED_FILES}

    @staticmethod
    def _path(root, username, module_id):
        if not isinstance(module_id, str) or module_id not in REQUIRED_FILES:
            raise TaskError("module_unknown", "小屋不支持这个模块")
        if root is None:
            raise TaskError("module_storage_unavailable", "插件数据目录暂时不可用")
        return Path(root) / "dashboard_modules" / digest(username) / f"{module_id}.zip"

    async def status(self, root, username, *, refresh=False):
        installed = {}
        for module_id in REQUIRED_FILES:
            path = self._path(root, username, module_id)
            item = await asyncio.to_thread(_read, path, module_id)
            if item:
                installed[module_id] = item
        result = {"installed": installed}
        if refresh:
            async with aiohttp.ClientSession(trust_env=True, timeout=aiohttp.ClientTimeout(total=10)) as session:
                available = await _catalog(session)
                for module_id, item in installed.items():
                    if (item.get("version") and module_id in available
                            and _version(item["version"]) > _version(available[module_id]["version"])):
                        del available[module_id]
                result["available"] = available
        return result

    async def content(self, root, username, module_id):
        path = self._path(root, username, module_id)
        result = await asyncio.to_thread(_read, path, module_id, content=True)
        return result or {}

    async def change(self, root, username, module_id, action, version=None):
        path = self._path(root, username, module_id)
        async with self._locks[module_id]:
            if action == "remove":
                await asyncio.to_thread(path.unlink, missing_ok=True)
                return {}
            _validate(action == "install")
            current = await asyncio.to_thread(_read, path, module_id)
            if current and not current.get("damaged"):
                _validate(_version(version) >= _version(current["version"]))
            connector = aiohttp.TCPConnector(limit=4)
            async with aiohttp.ClientSession(connector=connector, trust_env=True,
                                             timeout=aiohttp.ClientTimeout(total=60)) as session:
                info = (await _catalog(session)).get(module_id)
                if not info or info["version"] != version:
                    raise TaskError("module_version_changed", "模块版本有变，请重新检查更新")
                tag = f"{module_id}-v{version}"
                prefix = f"modules/{module_id}/"
                raw = await _fetch(session, tag, prefix + "manifest.json", MAX_MANIFEST_BYTES)
                manifest = _manifest(raw, module_id)
                _validate(_metadata(manifest, module_id) == info)
                files = manifest["files"]
                payloads = await asyncio.gather(*(
                    _fetch(session, tag, prefix + file["path"], file["size"], file["sha256"])
                    for file in files))
            await asyncio.to_thread(_replace, path, raw, files, payloads)
            return info
