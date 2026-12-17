"""Immutable file evidence shared by album preview, purge and retention."""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import secrets
import time

from .fs_paths import path_stat, remove_file
from .generated_album import _directory_identity, _unchanged_copy


_CONFIRMATION_KEY = secrets.token_bytes(32)
_PREVIEW_TTL = 600


def confirmation(evidence, token=None):
    """Bind a short-lived confirmation to an exact scope and immutable plan."""
    now = int(time.time())
    if token is None:
        created = f"{now:012x}"
    elif isinstance(token, str) and len(token) == 64 and token.isascii():
        created = token[:12]
        try:
            if not 0 <= now - int(created, 16) <= _PREVIEW_TTL:
                return None
        except ValueError:
            return None
    else:
        return None
    payload = json.dumps([created, evidence], sort_keys=True, separators=(",", ":")).encode()
    signed = created + hmac.digest(_CONFIRMATION_KEY, payload, "sha256").hex()[:52]
    return signed if token is None or hmac.compare_digest(signed, token) else None


def file_proof(root: Path, name: str, digest: str, *, size=None) -> dict | None:
    """Reject redirects, hard links, unowned content and edited copies."""
    relative = Path(name)
    if (not name or relative.is_absolute() or relative.drive or ".." in relative.parts
            or relative.as_posix() != name or ":" in name):
        return None
    path = root / relative
    if path.absolute() != path.resolve():
        return None
    directory = _directory_identity(path.parent)
    info = path_stat(path)
    if directory is None or info is None or (size is not None and size != info.st_size):
        return None
    identity = _unchanged_copy(path, info.st_size, digest)
    if not identity or _directory_identity(path.parent) != directory:
        return None
    return {"name": name, "digest": digest, "size": info.st_size,
            "directory": list(directory), "identity": list(identity)}


def remove_verified(root: Path, proof: dict) -> str:
    """Never treat a changed file as the one that was previewed."""
    name = proof["name"]
    if file_proof(root, name, proof["digest"], size=proof["size"]) != proof:
        return "retained"
    return "removed" if remove_file(root / name, retry_delays=()) else "retained"


COPY_PREFIX = "image.album.copy.v1:"


def copy_key(owner: str, image_id: str = "") -> str:
    prefix = COPY_PREFIX + hashlib.sha256(owner.encode()).hexdigest() + ":"
    return prefix + hashlib.sha256(image_id.encode()).hexdigest() if image_id else prefix


def copy_records(runtime, owner: str) -> dict[str, dict]:
    """Return only files this plugin materialized for this exact role."""
    prefix = copy_key(owner)
    records = {}
    for row in runtime.read_all(
        "SELECT key,value FROM runtime_metadata WHERE key >= ? AND key < ?",
        (prefix, prefix[:-1] + ";"),
    ):
        doc = json.loads(row["value"])
        if not isinstance(doc, dict) or not doc.get("image_id") or row["key"] != copy_key(owner, doc["image_id"]):
            raise ValueError("album copy identity unavailable")
        records[doc["image_id"]] = doc
    return records


def save_copy_record(db, owner: str, record: dict):
    db.execute(
        "INSERT INTO runtime_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (copy_key(owner, record["image_id"]), json.dumps(record, separators=(",", ":"))),
    )
