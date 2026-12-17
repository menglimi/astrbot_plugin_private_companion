"""Role-scoped, human-browsable materialization for generated album images.

The immutable content-addressed hash store under ``media/conversation-images/``
and SQLite payload rows remain the canonical source of truth and are never
mutated or deleted. This module maintains an incremental, browsable folder
under ``media/generated-album/`` with independently editable copies.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
from threading import Lock

from .fs_paths import atomic_write_bytes, fs_path, path_stat
from .image_payloads import image_extension


GENERATED_ALBUM_DIRNAME = "generated-album"
ALBUM_HIDDEN_KEY_PREFIX = "image.album.hidden.v1:"
ALBUM_RETENTION_KEY_PREFIX = "image.album.copy-retention.v1:"
_SAFE_ROLE_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?$")
_SHORT_ID_SUFFIX_RE = re.compile(r"-([0-9a-f]{12})$")
_ALBUM_SYNC_LOCK = Lock()
_ALBUM_COPY_CONFIRMATION_KEY = secrets.token_bytes(32)
_WINDOWS_RESERVED_NAMES = frozenset({
    "con", "prn", "aux", "nul",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
})


def copy_retention_policy(*, enabled=False, max_age_days=0, max_images=0):
    if (type(enabled) is not bool or type(max_age_days) is not int or not 0 <= max_age_days <= 3650
            or type(max_images) is not int or not 0 <= max_images <= 50000
            or (enabled and not (max_age_days or max_images))):
        raise ValueError("invalid album copy retention policy")
    return {"enabled": enabled, "max_age_days": max_age_days, "max_images": max_images}


def read_copy_retention(runtime, owner):
    """Project the shared per-role policy onto the original three public fields."""
    from .album_retention import read_album_retention_policy

    policy = read_album_retention_policy(runtime, owner)
    return {"enabled": policy.enabled, "max_age_days": policy.max_age_days, "max_images": policy.max_images}


def expired_copy_ids(entries, policy, *, at):
    """Rank authorized originals by generation time without retaining their image bytes."""
    if not policy["enabled"]:
        return set()
    cutoff = at - timedelta(days=policy["max_age_days"]) if policy["max_age_days"] else None
    dated = []
    expired = set()
    for entry in entries:
        try:
            created = datetime.fromisoformat(entry.created_at)
        except (TypeError, ValueError):
            continue
        if created.tzinfo is None:
            continue
        if cutoff and created < cutoff:
            expired.add(entry.image_id)
        elif policy["max_images"]:
            dated.append((created, entry.image_id))
    dated.sort(reverse=True)
    expired.update(image_id for _, image_id in dated[policy["max_images"]:])
    return expired


def hidden_album_ids(runtime, context):
    row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?",
                           (ALBUM_HIDDEN_KEY_PREFIX + context.key,))
    if row is None:
        return set()
    try:
        values = json.loads(row["value"])
    except (TypeError, ValueError):
        return set()
    return {item for item in values if type(item) is str and item} if isinstance(values, list) else set()


def _is_windows_reserved(name: str) -> bool:
    return name.split(".", 1)[0].lower() in _WINDOWS_RESERVED_NAMES


def safe_role_slug(role_id: str) -> str:
    """Convert any role identifier into a deterministic, path-safe directory name."""
    if not isinstance(role_id, str) or not role_id.strip():
        raise ValueError("role_id must be a non-empty string")
    if (
        _SAFE_ROLE_SLUG_RE.fullmatch(role_id) is not None
        and ".." not in role_id
        and not _is_windows_reserved(role_id)
    ):
        return role_id
    digest = hashlib.sha256(role_id.encode("utf-8")).hexdigest()[:12]
    cleaned = re.sub(r"[^a-z0-9]+", "-", role_id.lower()).strip("-")
    if len(cleaned) > 32:
        cleaned = cleaned[:32].rstrip("-")
    if not cleaned or _is_windows_reserved(cleaned):
        return f"role-{digest}"
    return f"{cleaned}-{digest}"


def generated_album_root(data_root: Path) -> Path:
    """Return ``<data_root>/media/generated-album`` after containment verification."""
    root = Path(data_root).resolve()
    media_dir = root / "media"
    if media_dir.is_symlink():
        raise ValueError("media directory cannot be a symlink")
    album_root = media_dir / GENERATED_ALBUM_DIRNAME
    if album_root.is_symlink():
        raise ValueError("generated album root cannot be a symlink")
    resolved = album_root.resolve()
    if resolved != album_root:
        raise ValueError("generated album root resolves to another directory")
    return resolved


def role_album_dir(data_root: Path, role_id: str | None = None, *, owner: str | None = None) -> Path:
    """Resolve the role-scoped generated album directory with strict traversal guards."""
    base = generated_album_root(data_root)
    if role_id is None:
        return base
    if not isinstance(role_id, str):
        raise ValueError("role_id must be a string or None")
    if not role_id.strip():
        return base
    slug = safe_role_slug(role_id)
    if owner is not None:
        owner_suffix = hashlib.sha256(owner.encode("utf-8")).hexdigest()[:12]
        slug = f"{slug}-{owner_suffix}"
    candidate = base / slug
    if candidate.is_symlink():
        raise ValueError("generated album role folder cannot be a symlink")
    resolved = candidate.resolve()
    if resolved != candidate:
        raise ValueError("generated album role folder resolves to another directory")
    return resolved


def prepare_album_folder(data_root: Path, role_id: str | None, *, owner: str | None = None) -> Path:
    """Create the album directory and verify its actual path before use."""
    target = role_album_dir(data_root, role_id, owner=owner)
    target.mkdir(parents=True, exist_ok=True)
    if role_album_dir(data_root, role_id, owner=owner) != target:
        raise ValueError("generated album directory has moved")
    return target


def album_short_id(image_id: str) -> str:
    """Return a stable 12-hex-char identifier derived from one album image_id."""
    if not isinstance(image_id, str) or not image_id:
        raise ValueError("image_id must be a non-empty string")
    return hashlib.sha256(image_id.encode("utf-8")).hexdigest()[:12]


def _format_timestamp(created_at: str) -> str:
    if isinstance(created_at, str) and created_at.strip():
        try:
            parsed = datetime.fromisoformat(created_at.strip())
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc)
            return parsed.strftime("%Y%m%d-%H%M%S")
        except ValueError:
            digits = "".join(char for char in created_at if char.isdigit())
            if len(digits) >= 14:
                return f"{digits[:8]}-{digits[8:14]}"
    return "00000000-000000"


def _format_action(action: str) -> str:
    raw = action.strip().lower() if isinstance(action, str) else ""
    if raw.startswith("image."):
        raw = raw[len("image."):]
    cleaned = re.sub(r"[^a-z0-9_]+", "-", raw).strip("-_")
    if len(cleaned) > 24:
        cleaned = cleaned[:24].rstrip("-_")
    return cleaned or "image"


def album_filename(
    image_id: str,
    created_at: str,
    action: str,
    content: bytes,
    *,
    mime_type: str = "",
) -> str:
    """Build ``YYYYMMDD-HHMMSS-<action>-<short_id>.<ext>`` for one album image."""
    stamp = _format_timestamp(created_at)
    action_label = _format_action(action)
    short_id = album_short_id(image_id)
    extension = image_extension(content, mime_type)
    return f"{stamp}-{action_label}-{short_id}{extension}"


def _existing_album_files(album_dir: Path) -> tuple[set[str], dict[int, list[Path]]]:
    short_ids: set[str] = set()
    paths_by_size: dict[int, list[Path]] = {}
    with os.scandir(album_dir) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            match = _SHORT_ID_SUFFIX_RE.search(Path(entry.name).stem)
            if match is None:
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                size = entry.stat(follow_symlinks=False).st_size
            except OSError:
                continue
            short_ids.add(match.group(1))
            paths_by_size.setdefault(size, []).append(Path(entry.path))
    return short_ids, paths_by_size


def stream_sha256(stream) -> str:
    """Bound memory to a single chunk, including on Python 3.10."""
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(256 * 1024), b""):
        digest.update(block)
    return digest.hexdigest()


def _existing_content_hashes(paths: list[Path]) -> set[str]:
    hashes = set()
    for path in paths:
        try:
            with path.open("rb") as stream:
                hashes.add(stream_sha256(stream))
        except OSError:
            continue
    return hashes


def materialize_album_image(
    album_dir: Path,
    *,
    filename: str,
    content: bytes,
) -> bool:
    """Atomically write an independent copy if the album file is missing."""
    if not isinstance(content, bytes) or not content:
        raise ValueError("album image content must be non-empty bytes")
    if not isinstance(filename, str) or not filename or "/" in filename or "\\" in filename or filename in {".", ".."}:
        raise ValueError("album image filename must be a single safe filename")
    base = album_dir.resolve()
    target = base / filename
    if target.parent != base:
        raise ValueError("album image target escapes album directory")
    if target.is_symlink():
        raise ValueError("album image target cannot be a symlink")
    if path_stat(target) is not None:
        return False

    return atomic_write_bytes(
        target,
        content,
        prefix=".album-",
        suffix=".tmp",
        skip_if_same_size=False,
    )


def sync_generated_album_folder(
    data_root: Path,
    entries=(),
    *,
    role_id: str | None = None,
    owner: str | None = None,
    runtime=None,
) -> dict:
    """Incrementally materialize missing generated album entries for one role."""
    resolved_target = prepare_album_folder(data_root, role_id, owner=owner)

    with _ALBUM_SYNC_LOCK:
        from .album_files import copy_records, file_proof, save_copy_record

        tracked = bool(owner and role_id and runtime is not None)
        records = copy_records(runtime, owner) if tracked else {}
        created = []
        existing, paths_by_size = _existing_album_files(resolved_target)
        content_hashes: dict[int, set[str]] = {}
        synced_count = 0
        total_count = 0
        for entry in entries:
            image_id = getattr(entry, "image_id", None)
            content = getattr(entry, "content", None)
            if not isinstance(image_id, str) or not image_id or not isinstance(content, bytes) or not content:
                continue
            total_count += 1
            short_id = album_short_id(image_id)
            if short_id in existing:
                continue
            size = len(content)
            if size not in content_hashes:
                content_hashes[size] = _existing_content_hashes(paths_by_size.get(size, []))
            digest = hashlib.sha256(content).hexdigest()
            prior = records.get(image_id)
            if (prior and prior.get("state") == "retired" and prior["proof"]["digest"] == digest):
                continue
            if digest in content_hashes[size]:
                continue
            descriptor = getattr(entry, "descriptor", None)
            filename = album_filename(image_id, getattr(entry, "created_at", ""),
                                      getattr(entry, "action", ""), content,
                                      mime_type=getattr(descriptor, "mime_type", ""))
            if materialize_album_image(resolved_target, filename=filename, content=content):
                synced_count += 1
                content_hashes[size].add(digest)
                if tracked:
                    proof = file_proof(resolved_target, filename, digest, size=size)
                    if proof is not None:
                        created.append({"image_id": image_id, "state": "active", "proof": proof,
                                        "created_at": entry.created_at})
            existing.add(short_id)
        if created:
            with runtime.transaction() as db:
                for record in created:
                    save_copy_record(db, owner, record)

    return {
        "path": str(resolved_target),
        "synced_count": synced_count,
        "total_count": total_count,
    }


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory_identity(path: Path) -> tuple[int, int] | None:
    try:
        info = os.lstat(fs_path(path))
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode) or _is_reparse_point(info) or not info.st_ino:
        raise ValueError("the album directory must be a regular directory")
    return info.st_dev, info.st_ino


def _copy_identity(info: os.stat_result) -> tuple[int, int, int, int] | None:
    if not stat.S_ISREG(info.st_mode) or _is_reparse_point(info) or info.st_nlink != 1 or not info.st_ino:
        return None
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _unchanged_copy(path: Path, size: int, digest: str) -> tuple[int, ...] | None:
    target = fs_path(path)
    try:
        before = os.lstat(target)
        identity = _copy_identity(before)
        if identity is None or before.st_size != size:
            return None
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(target, flags), "rb") as stream:
            if _copy_identity(os.fstat(stream.fileno())) != identity:
                return None
            if stream_sha256(stream) != digest:
                return None
            if _copy_identity(os.fstat(stream.fileno())) != identity:
                return None
        after = os.lstat(target)
    except OSError:
        return None
    if _copy_identity(after) != identity or after.st_ctime_ns != before.st_ctime_ns:
        return None
    return (*identity, after.st_ctime_ns)


def cleanup_generated_album_copies(
    data_root: Path, entries, *, role_id: str, owner: str, scope_key: str,
    confirmation_token: str | None = None,
) -> dict | None:
    """Preview or remove exact, unedited materializations of authorized album entries."""
    if not role_id or not owner:
        raise ValueError("album copy cleanup requires a role and owner")
    expected = {}
    for entry in entries:
        content = entry.content
        filename = album_filename(entry.image_id, entry.created_at, entry.action, content,
                                  mime_type=entry.descriptor.mime_type)
        expected[filename] = (len(content), hashlib.sha256(content).hexdigest())

    with _ALBUM_SYNC_LOCK:
        directory = role_album_dir(data_root, role_id, owner=owner)
        folder_identity = _directory_identity(directory)
        candidates = {}
        if folder_identity is not None:
            for filename, (size, digest) in expected.items():
                identity = _unchanged_copy(directory / filename, size, digest)
                if identity is not None:
                    candidates[filename] = (identity, digest)
        evidence = json.dumps([scope_key, str(directory), folder_identity, candidates], sort_keys=True)
        token = hmac.digest(_ALBUM_COPY_CONFIRMATION_KEY, evidence.encode("utf-8"), "sha256").hex()
        if confirmation_token is None:
            return {
                "confirmation_token": token if candidates else None,
                "remove_count": len(candidates),
                "remove_bytes": sum(expected[name][0] for name in candidates),
            }
        if not candidates or not hmac.compare_digest(confirmation_token, token):
            return None

        removed_count = 0
        removed_bytes = 0
        for filename, (identity, digest) in candidates.items():
            path = directory / filename
            size = expected[filename][0]
            try:
                if (role_album_dir(data_root, role_id, owner=owner) != directory
                        or _directory_identity(directory) != folder_identity):
                    break
                if _unchanged_copy(path, size, digest) != identity:
                    continue
                os.unlink(fs_path(path))
            except (OSError, ValueError):
                continue
            removed_count += 1
            removed_bytes += size
        return {"removed_count": removed_count, "removed_bytes": removed_bytes,
                "missed_count": len(candidates) - removed_count}
