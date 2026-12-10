"""Role-scoped, human-browsable materialization for generated album images.

The immutable content-addressed hash store under ``media/conversation-images/``
and SQLite payload rows remain the canonical source of truth. This module
maintains an incremental, browsable folder under ``media/generated-album/``
using same-filesystem hardlinks (with automatic copy fallback when hardlinking
is unsupported or crosses devices) so album materialization avoids duplicating
image bytes on disk.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from threading import Lock

from .fs_paths import atomic_write_bytes, path_stat, remove_file
from .image_payloads import image_extension, image_root


GENERATED_ALBUM_DIRNAME = "generated-album"
ALBUM_HIDDEN_KEY_PREFIX = "image.album.hidden.v1:"
ALBUM_PURGED_KEY_PREFIX = "image.album.purged.v1:"
ALBUM_RETENTION_KEY_PREFIX = "image.album.retention.v1:"
ALBUM_RETENTION_DAYS_KEY = "image.album.retention_days"
ALBUM_RETENTION_MAX_COUNT_KEY = "image.album.retention_max_count"
ALBUM_RETENTION_MAX_DAYS = 3650
ALBUM_RETENTION_MAX_COUNT = 50000
ALBUM_RETENTION_DEFAULTS = {
    "retention_days": 0,
    "retention_max_count": 0,
}
_SAFE_ROLE_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?$")
_SHORT_ID_SUFFIX_RE = re.compile(r"-([0-9a-f]{12})$")
_ALBUM_SYNC_LOCK = Lock()
_WINDOWS_RESERVED_NAMES = frozenset({
    "con", "prn", "aux", "nul",
    *(f"com{index}" for index in range(1, 10)),
    *(f"lpt{index}" for index in range(1, 10)),
})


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


def _read_metadata_id_set(runtime, key: str, *, connection=None) -> set[str]:
    if connection is not None:
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key=?", (key,)).fetchone()
    else:
        read_one = getattr(runtime, "read_one", None)
        if not callable(read_one):
            return set()
        row = read_one("SELECT value FROM runtime_metadata WHERE key=?", (key,))
    if row is None:
        return set()
    try:
        values = json.loads(row["value"])
    except (TypeError, ValueError):
        return set()
    return {item for item in values if type(item) is str and item} if isinstance(values, list) else set()


def purged_album_ids(runtime, context, *, owner: str | None = None) -> set[str]:
    """Return tombstoned image IDs that must never be resurrected into the album."""
    context_key = getattr(context, "key", None)
    tombstones = _read_metadata_id_set(runtime, ALBUM_PURGED_KEY_PREFIX + context_key) if isinstance(context_key, str) and context_key else set()
    if isinstance(owner, str) and owner:
        tombstones.update(_read_metadata_id_set(runtime, ALBUM_PURGED_KEY_PREFIX + "role:" + owner))
    return tombstones


def all_purged_album_ids(runtime) -> set[str]:
    """Return all tombstoned album image IDs recorded across roles/contexts."""
    read_all = getattr(runtime, "read_all", None)
    if not callable(read_all):
        return set()
    rows = read_all(
        "SELECT value FROM runtime_metadata WHERE key >= ? AND key < ?",
        (ALBUM_PURGED_KEY_PREFIX, ALBUM_PURGED_KEY_PREFIX[:-1] + ";"),
    )
    tombstones: set[str] = set()
    for row in rows:
        try:
            values = json.loads(row["value"])
        except (TypeError, ValueError):
            continue
        if isinstance(values, list):
            tombstones.update(item for item in values if type(item) is str and item)
    return tombstones


def record_purged_album_ids(runtime, context, image_ids, *, owner: str | None = None, connection=None) -> set[str]:
    """Persist purge tombstones for ``image_ids`` inside an active or new transaction."""
    cleaned = [item for item in image_ids if type(item) is str and item]

    def _apply(conn) -> set[str]:
        keys = [ALBUM_PURGED_KEY_PREFIX + context.key]
        if isinstance(owner, str) and owner:
            keys.append(ALBUM_PURGED_KEY_PREFIX + "role:" + owner)
        merged: set[str] = set()
        for meta_key in keys:
            existing = _read_metadata_id_set(runtime, meta_key, connection=conn)
            existing.update(cleaned)
            payload = json.dumps(sorted(existing), ensure_ascii=True, separators=(",", ":"))
            conn.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (meta_key, payload),
            )
            merged.update(existing)
        return merged

    if connection is not None:
        return _apply(connection)
    with runtime.transaction() as conn:
        return _apply(conn)


def validate_album_retention_policy(retention_days: int = 0, retention_max_count: int = 0) -> dict:
    """Validate optional album retention bounds (0 disables each rule)."""
    if (type(retention_days) is not int or isinstance(retention_days, bool)
            or not 0 <= retention_days <= ALBUM_RETENTION_MAX_DAYS):
        raise ValueError(f"retention_days must be an integer between 0 and {ALBUM_RETENTION_MAX_DAYS}")
    if (type(retention_max_count) is not int or isinstance(retention_max_count, bool)
            or not 0 <= retention_max_count <= ALBUM_RETENTION_MAX_COUNT):
        raise ValueError(f"retention_max_count must be an integer between 0 and {ALBUM_RETENTION_MAX_COUNT}")
    return {
        "retention_days": retention_days,
        "retention_max_count": retention_max_count,
        ALBUM_RETENTION_DAYS_KEY: retention_days,
        ALBUM_RETENTION_MAX_COUNT_KEY: retention_max_count,
    }


def read_album_retention_policy(runtime, owner: str) -> dict:
    """Read role-scoped album retention settings (defaults disabled: 0 / 0)."""
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key=?",
        (ALBUM_RETENTION_KEY_PREFIX + str(owner or ""),),
    )
    if row is None:
        return validate_album_retention_policy(0, 0)
    try:
        parsed = json.loads(row["value"])
    except (TypeError, ValueError):
        return validate_album_retention_policy(0, 0)
    if not isinstance(parsed, dict):
        return validate_album_retention_policy(0, 0)
    days = parsed.get("retention_days", parsed.get(ALBUM_RETENTION_DAYS_KEY, 0))
    max_count = parsed.get("retention_max_count", parsed.get(ALBUM_RETENTION_MAX_COUNT_KEY, 0))
    try:
        return validate_album_retention_policy(days, max_count)
    except ValueError:
        return validate_album_retention_policy(0, 0)


def write_album_retention_policy(runtime, owner: str, *, retention_days: int = 0, retention_max_count: int = 0) -> dict:
    """Persist validated role-scoped album retention settings."""
    policy = validate_album_retention_policy(retention_days, retention_max_count)
    payload = json.dumps(
        {
            "retention_days": policy["retention_days"],
            "retention_max_count": policy["retention_max_count"],
        },
        ensure_ascii=True,
        separators=(",", ":"),
    )
    with runtime.transaction() as connection:
        connection.execute(
            "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (ALBUM_RETENTION_KEY_PREFIX + str(owner or ""), payload),
        )
    return policy


def remove_album_files_for_ids(
    data_root: Path,
    image_ids,
    *,
    role_id: str | None = None,
    owner: str | None = None,
) -> dict:
    """Delete materialized album files matching ``image_ids`` under ``generated-album``."""
    short_ids = {album_short_id(iid) for iid in image_ids if isinstance(iid, str) and iid}
    if not short_ids:
        return {"removed_files": 0, "freed_bytes": 0}
    base = generated_album_root(data_root)
    candidate_dirs: list[Path] = []
    seen_dirs: set[Path] = set()
    for rid, own in ((role_id, owner), (role_id, None), (None, None)):
        try:
            d = role_album_dir(data_root, rid, owner=own)
        except ValueError:
            continue
        if d not in seen_dirs and d.is_dir() and not d.is_symlink():
            seen_dirs.add(d)
            candidate_dirs.append(d)
    removed_files = 0
    freed_bytes = 0
    with _ALBUM_SYNC_LOCK:
        for directory in candidate_dirs:
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if entry.name.startswith("."):
                            continue
                        match = _SHORT_ID_SUFFIX_RE.search(Path(entry.name).stem)
                        if match is None or match.group(1) not in short_ids:
                            continue
                        try:
                            if not entry.is_file(follow_symlinks=False):
                                continue
                            st = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        target = Path(entry.path).resolve()
                        if not target.is_relative_to(base):
                            continue
                        if remove_file(target):
                            removed_files += 1
                            # Only count freed bytes when this was the last link.
                            if getattr(st, "st_nlink", 1) <= 1:
                                freed_bytes += int(st.st_size)
            except OSError:
                continue
    return {"removed_files": removed_files, "freed_bytes": freed_bytes}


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
    if not resolved.is_relative_to(root):
        raise ValueError("generated album root escapes data root")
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
    if resolved == base or resolved.parent != base or not resolved.is_relative_to(base):
        raise ValueError("generated album role folder escapes album root")
    return resolved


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


def _existing_content_hashes(paths: list[Path]) -> set[str]:
    hashes = set()
    for path in paths:
        try:
            with path.open("rb") as stream:
                hashes.add(hashlib.file_digest(stream, "sha256").hexdigest())
        except OSError:
            continue
    return hashes


def _copy2_atomic(source_path: Path, target: Path, base: Path) -> bool:
    """Atomically copy ``source_path`` into ``target`` using ``shutil.copy2``."""
    fd, tmp_name = tempfile.mkstemp(prefix=".album-", suffix=".tmp", dir=str(base))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(os.fspath(source_path), os.fspath(tmp_path))
        os.replace(os.fspath(tmp_path), os.fspath(target))
        return True
    except BaseException:
        remove_file(tmp_path)
        raise


def materialize_album_image(
    album_dir: Path,
    *,
    filename: str,
    content: bytes,
    source_path: Path | None = None,
    prefer_hardlink: bool = True,
) -> bool:
    """Materialize one album image, preferring a hardlink from ``source_path`` with ``shutil.copy2`` fallback."""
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

    if source_path is not None:
        src = Path(source_path)
        if src.is_file() and not src.is_symlink():
            if prefer_hardlink:
                try:
                    os.link(os.fspath(src), os.fspath(target))
                    return True
                except FileExistsError:
                    return False
                except OSError:
                    pass
            return _copy2_atomic(src, target, base)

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
    purged_ids=(),
    prefer_hardlink: bool = True,
) -> dict:
    """Incrementally materialize missing generated album entries for one role."""
    base = generated_album_root(data_root)
    target = role_album_dir(data_root, role_id, owner=owner)
    target.mkdir(parents=True, exist_ok=True)
    # Re-verify containment after directory creation in case of symlink swaps.
    resolved_target = target.resolve()
    if role_id is not None and isinstance(role_id, str) and role_id.strip():
        if resolved_target == base or resolved_target.parent != base or not resolved_target.is_relative_to(base):
            raise ValueError("generated album role folder escapes album root")
    elif not resolved_target.is_relative_to(Path(data_root).resolve()):
        raise ValueError("generated album root escapes data root")

    purged_set = {item for item in (purged_ids or ()) if isinstance(item, str) and item}
    purged_short_ids = {album_short_id(item) for item in purged_set}
    canonical_dir = image_root(data_root)

    with _ALBUM_SYNC_LOCK:
        existing, paths_by_size = _existing_album_files(resolved_target)
        content_hashes: dict[int, set[str]] = {}
        synced_count = 0
        total_count = 0
        hardlinked_count = 0
        for entry in entries:
            image_id = getattr(entry, "image_id", None)
            content = getattr(entry, "content", None)
            if not isinstance(image_id, str) or not image_id or not isinstance(content, bytes) or not content:
                continue
            short_id = album_short_id(image_id)
            if image_id in purged_set or short_id in purged_short_ids:
                continue
            total_count += 1
            if short_id in existing:
                continue
            size = len(content)
            if size not in content_hashes:
                content_hashes[size] = _existing_content_hashes(paths_by_size.get(size, []))
            digest = hashlib.sha256(content).hexdigest()
            if digest in content_hashes[size]:
                continue
            descriptor = getattr(entry, "descriptor", None)
            mime_type = getattr(descriptor, "mime_type", "")
            filename = album_filename(image_id, getattr(entry, "created_at", ""),
                                      getattr(entry, "action", ""), content,
                                      mime_type=mime_type)
            source_path = None
            candidate_src = canonical_dir / (digest + image_extension(content, mime_type))
            try:
                if (candidate_src.is_file() and not candidate_src.is_symlink()
                        and candidate_src.stat().st_size == size):
                    source_path = candidate_src
            except OSError:
                source_path = None
            if materialize_album_image(
                resolved_target,
                filename=filename,
                content=content,
                source_path=source_path,
                prefer_hardlink=prefer_hardlink,
            ):
                synced_count += 1
                content_hashes[size].add(digest)
                if source_path is not None:
                    try:
                        if os.path.samefile(source_path, resolved_target / filename):
                            hardlinked_count += 1
                    except OSError:
                        pass
            existing.add(short_id)

    return {
        "path": str(resolved_target),
        "synced_count": synced_count,
        "total_count": total_count,
        "hardlinked_count": hardlinked_count,
    }
