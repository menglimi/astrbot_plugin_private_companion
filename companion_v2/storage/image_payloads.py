"""File-backed image bodies with a small SQLite marker.

Generated and inbound images used to be stored as large BLOBs in
``conversation_image_payloads``.  The table keeps the immutable manifest and
authority columns, while the bytes live under the installation data root.
Rows written before the migration still carry their BLOB until the explicit
migration tool rewrites them; reads accept both shapes.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
import re

from .fs_paths import atomic_write_bytes, read_file_bytes

MARKER_PREFIX = b"\x00PCIMG1/"
PURGED_MARKER_PREFIX = b"\x00PCIMG1/purged:"
_MARKER_NAME_RE = re.compile(r"^[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ImagePayloadPurgedError(FileNotFoundError):
    """Raised when an image payload row has been physically purged and tombstoned."""


def image_extension(content: bytes, mime_type: str = "") -> str:
    value = (mime_type or "").lower()
    if value in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
        return {"image/png": ".png", "image/jpeg": ".jpg",
                "image/webp": ".webp", "image/gif": ".gif"}[value]
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if content.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ".webp"
    if content[:6] in {b"GIF87a", b"GIF89a"}:
        return ".gif"
    return ".bin"


def image_root(data_root: Path) -> Path:
    return Path(data_root) / "media" / "conversation-images"


def _as_bytes(value) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, bytes):
        return value
    return None


def is_purged_marker(value) -> bool:
    raw = _as_bytes(value)
    return raw is not None and raw.startswith(PURGED_MARKER_PREFIX)


def purged_marker(sha256_hex: str) -> bytes:
    normalized = str(sha256_hex or "").strip().lower()
    if _SHA256_RE.fullmatch(normalized) is None:
        raise ValueError("purged marker requires a 64-char hex sha256")
    return PURGED_MARKER_PREFIX + normalized.encode("ascii")


def is_marker(value) -> bool:
    raw = _as_bytes(value)
    return raw is not None and raw.startswith(MARKER_PREFIX) and not raw.startswith(PURGED_MARKER_PREFIX)


def marker_filename(value) -> str | None:
    """Extract the validated ``<sha256>.<ext>`` filename from a live marker, or None."""
    raw = _as_bytes(value)
    if raw is None and isinstance(value, str):
        try:
            raw = value.encode("ascii")
        except UnicodeEncodeError:
            return None
    if raw is None or not is_marker(raw):
        return None
    try:
        name = raw[len(MARKER_PREFIX):].decode("ascii", errors="strict")
    except UnicodeDecodeError:
        return None
    return name if _MARKER_NAME_RE.fullmatch(name) is not None else None


def marker_sha256(value) -> str | None:
    """Extract the 64-hex sha256 from either a live marker or a purged tombstone."""
    raw = _as_bytes(value)
    if raw is None and isinstance(value, str):
        try:
            raw = value.encode("ascii")
        except UnicodeEncodeError:
            return None
    if raw is None:
        return None
    if is_purged_marker(raw):
        try:
            digest_hex = raw[len(PURGED_MARKER_PREFIX):].decode("ascii", errors="strict")
        except UnicodeDecodeError:
            return None
        return digest_hex if _SHA256_RE.fullmatch(digest_hex) is not None else None
    name = marker_filename(raw)
    return name[:64] if name else None


def store_image(data_root: Path, content: bytes, *, mime_type: str = "") -> bytes:
    """Write one body atomically and return the marker persisted in SQLite."""
    if not isinstance(content, bytes) or not content:
        raise ValueError("image content must be non-empty bytes")
    if is_marker(content) or is_purged_marker(content):
        return bytes(content)
    root = image_root(data_root)
    digest = hashlib.sha256(content).hexdigest()
    name = digest + image_extension(content, mime_type)
    target = root / name
    atomic_write_bytes(target, content, prefix=".image-", suffix=".tmp")
    return MARKER_PREFIX + name.encode("ascii")


def load_image(data_root: Path, value) -> bytes:
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, bytearray):
        value = bytes(value)
    if not isinstance(value, bytes):
        raise ValueError("image payload is not bytes")
    if is_purged_marker(value):
        raise ImagePayloadPurgedError("image payload was purged")
    if not is_marker(value):
        return value
    name = value[len(MARKER_PREFIX):].decode("ascii", errors="strict")
    if not name or _MARKER_NAME_RE.fullmatch(name) is None:
        raise ValueError("image payload marker is invalid")
    path = image_root(data_root) / name
    return read_file_bytes(path)


def migration_rows(connection):
    return connection.execute(
        "SELECT parent_id, parent_lineage, parent_revision, position, content "
        "FROM conversation_image_payloads ORDER BY parent_id, parent_revision, position"
    ).fetchall()


def migrate_image_payloads(data_root: Path, connection, *, batch_size: int = 128,
                           commit=None) -> dict:
    """Move legacy BLOBs to files; returns counts for the maintenance report.

    ``commit`` is called after every batch when supplied.  The in-process
    startup migration uses it so a large 700 MB conversion never holds the
    single SQLite writer lock long enough to fail a live reply transaction.
    """
    changed = 0
    skipped = 0
    pending = []
    for row in migration_rows(connection):
        content = row[4]
        if is_marker(content) or is_purged_marker(content):
            skipped += 1
            continue
        marker = store_image(data_root, bytes(content))
        pending.append((marker, row[0], row[1], row[2], row[3]))
        changed += 1
        if len(pending) >= batch_size:
            connection.executemany(
                "UPDATE conversation_image_payloads SET content = ? "
                "WHERE parent_id = ? AND parent_lineage = ? AND parent_revision = ? AND position = ?",
                pending,
            )
            if callable(commit):
                commit()
            pending.clear()
    if pending:
        connection.executemany(
            "UPDATE conversation_image_payloads SET content = ? "
            "WHERE parent_id = ? AND parent_lineage = ? AND parent_revision = ? AND position = ?",
            pending,
        )
        if callable(commit):
            commit()
    return {"migrated": changed, "already_file_backed": skipped}
