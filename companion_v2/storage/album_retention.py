"""Opt-in album retention policy and 3-store orphan audit diagnostics (#1326).

Design invariants:
- **Opt-in by default**: ``AlbumRetentionPolicy.enabled`` defaults to ``False`` with
  unlimited age/count (``0``), strictly preserving existing storage behavior until an
  operator explicitly opts in.
- **3-store visibility**: Audits disk usage and unreferenced orphans across all three
  image stores:
  1. ``<data_root>/media/conversation-images/``
  2. ``<data_root>/media/generated-album/``
  3. ``<data_root>/extensions/image/native_v2/media/images/``
- **Zero broken references**: Active role reference assets and today's active daily
  outfit photos are always protected from retention pruning; orphan sweeps enforce
  a grace period (default 300s) and re-check live SQLite references before unlinking.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time
from typing import Any

from companion_v2.storage.fs_paths import fs_path, iter_files_under, path_stat, remove_file
from companion_v2.storage.generated_album import (
    ALBUM_HIDDEN_KEY_PREFIX,
    generated_album_root,
    role_album_dir,
)
from companion_v2.storage.image_payloads import MARKER_PREFIX, image_root
from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile, apply_sidecar_pragmas


ALBUM_RETENTION_POLICY_PREFIX = "image.album.retention.policy.v1:"
DEFAULT_ORPHAN_GRACE_SECONDS = 300.0
MAX_RETENTION_DAYS = 3650
MAX_RETENTION_IMAGES = 50000

_RETENTION_LOCK = Lock()
_ORPHAN_CONFIRMATION_KEY = secrets.token_bytes(32)
_PURGED_MARKER_PREFIX = b"\x00PCIMG1/purged:"
_NATIVE_IMAGE_FILE_MARKER = b"\x00PCNIMG1/"
_MARKER_NAME_RE = re.compile(r"^[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")
_NATIVE_MARKER_REL_RE = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")
_MARKER_TEXT_RE = re.compile(r"\x00PCIMG1/([0-9a-f]{64}\.(?:png|jpg|webp|gif|bin))")
_MARKER_JSON_ESC_RE = re.compile(r"\\u0000PCIMG1/([0-9a-f]{64}\.(?:png|jpg|webp|gif|bin))")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SHORT_ID_SUFFIX_RE = re.compile(r"-([0-9a-f]{12})$")
_DAILY_OUTFIT_META_PREFIX = "role.daily_outfit.v1:"
_DAILY_OUTFIT_META_END = "role.daily_outfit.v1;"
_EXTERNAL_ALBUM_PREFIX = "external-generated-album.v1:"
_EXTERNAL_ALBUM_END = "external-generated-album.v1;"


@dataclass(frozen=True)
class AlbumRetentionPolicy:
    """Opt-in retention settings; defaults preserve existing keep-forever behavior."""

    enabled: bool = False
    max_age_days: int = 0
    max_images: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "max_age_days": self.max_age_days,
            "max_images": self.max_images,
        }

    @classmethod
    def parse(cls, value: Any) -> "AlbumRetentionPolicy":
        if value is None:
            return cls()
        if type(value) is not dict:
            raise ValueError("album retention policy must be an object")
        allowed = {"enabled", "max_age_days", "max_images"}
        if set(value) - allowed:
            raise ValueError("album retention policy contains unknown fields")
        enabled = value.get("enabled", False)
        max_age_days = value.get("max_age_days", 0)
        max_images = value.get("max_images", 0)
        if (
            type(enabled) is not bool
            or type(max_age_days) is not int
            or type(max_images) is not int
            or not 0 <= max_age_days <= MAX_RETENTION_DAYS
            or not 0 <= max_images <= MAX_RETENTION_IMAGES
        ):
            raise ValueError("album retention policy bounds are invalid")
        return cls(enabled=enabled, max_age_days=max_age_days, max_images=max_images)


def read_album_retention_policy(runtime, owner: str) -> AlbumRetentionPolicy:
    """Read one role owner's opt-in retention policy (defaults to disabled)."""
    if not isinstance(owner, str) or not owner.strip():
        return AlbumRetentionPolicy()
    row = runtime.read_one(
        "SELECT value FROM runtime_metadata WHERE key = ?",
        (ALBUM_RETENTION_POLICY_PREFIX + owner,),
    )
    if row is None:
        return AlbumRetentionPolicy()
    try:
        return AlbumRetentionPolicy.parse(json.loads(row["value"]))
    except (TypeError, ValueError):
        return AlbumRetentionPolicy()


def save_album_retention_policy(runtime, owner: str, policy: AlbumRetentionPolicy) -> AlbumRetentionPolicy:
    """Persist one validated opt-in retention policy."""
    if not isinstance(owner, str) or not owner.strip():
        raise ValueError("retention policy owner must be non-empty")
    validated = AlbumRetentionPolicy.parse(policy.to_dict() if isinstance(policy, AlbumRetentionPolicy) else policy)
    payload = json.dumps(validated.to_dict(), ensure_ascii=True, separators=(",", ":"))
    with runtime.transaction() as connection:
        connection.execute(
            "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (ALBUM_RETENTION_POLICY_PREFIX + owner, payload),
        )
    return validated


def _table_exists(conn_or_rt, name: str) -> bool:
    sql = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    if hasattr(conn_or_rt, "read_one"):
        return conn_or_rt.read_one(sql, (name,)) is not None
    return conn_or_rt.execute(sql, (name,)).fetchone() is not None


def _live_marker_filename(value: Any) -> str | None:
    if isinstance(value, memoryview):
        raw = value.tobytes()
    elif isinstance(value, bytearray):
        raw = bytes(value)
    elif isinstance(value, bytes):
        raw = value
    elif isinstance(value, str):
        try:
            raw = value.encode("ascii")
        except UnicodeEncodeError:
            return None
    else:
        return None
    if not raw.startswith(MARKER_PREFIX) or raw.startswith(_PURGED_MARKER_PREFIX):
        return None
    try:
        name = raw[len(MARKER_PREFIX):].decode("ascii", errors="strict")
    except UnicodeDecodeError:
        return None
    return name if _MARKER_NAME_RE.fullmatch(name) is not None else None


def _discover_native_image_dir(data_root: Path) -> Path | None:
    rt_root = Path(data_root)
    for candidate in (
        rt_root / "extensions" / "image" / "native_v2",
        rt_root.parent / "extensions" / "image" / "native_v2",
        rt_root / "native_extensions" / "image_native",
        rt_root / "image_native",
        rt_root.parent / "native_extensions" / "image_native",
        rt_root.parent / "image_native",
    ):
        if (candidate / "native_image.sqlite3").is_file() or (candidate / "media" / "images").is_dir():
            return candidate
    return None


def _collect_live_conversation_image_names(runtime) -> set[str]:
    referenced: set[str] = set()
    if _table_exists(runtime, "conversation_image_payloads"):
        for row in runtime.read_all("SELECT content FROM conversation_image_payloads", ()):
            name = _live_marker_filename(row["content"])
            if name:
                referenced.add(name)
    if _table_exists(runtime, "runtime_metadata"):
        for row in runtime.read_all("SELECT value FROM runtime_metadata", ()):
            val = row["value"]
            if not isinstance(val, str) or "PCIMG1/" not in val:
                continue
            for m in _MARKER_TEXT_RE.finditer(val):
                referenced.add(m.group(1))
            if "\\u0000PCIMG1/" in val:
                for m in _MARKER_JSON_ESC_RE.finditer(val):
                    referenced.add(m.group(1))
    return referenced


def _collect_native_v2_referenced_rels(native_dir: Path) -> set[str] | None:
    db_path = native_dir / "native_image.sqlite3"
    if not db_path.is_file():
        return None
    profile = active_sqlite_tuning_profile()
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    referenced: set[str] = set()
    try:
        apply_sidecar_pragmas(
            conn,
            profile=profile,
            enable_wal=False,
            read_only=True,
            busy_timeout_ms=5000,
            foreign_keys=True,
        )
        if not _table_exists(conn, "artifacts"):
            return referenced
        for row in conn.execute("SELECT data FROM artifacts"):
            raw = bytes(row["data"]) if isinstance(row["data"], (bytes, bytearray, memoryview)) else b""
            if raw.startswith(_NATIVE_IMAGE_FILE_MARKER):
                try:
                    rel = raw[len(_NATIVE_IMAGE_FILE_MARKER):].decode("ascii", errors="strict")
                except UnicodeDecodeError:
                    continue
                if _NATIVE_MARKER_REL_RE.match(rel):
                    referenced.add(rel)
    finally:
        conn.close()
    return referenced


def _collect_hidden_short_ids(runtime) -> set[str]:
    hidden_short: set[str] = set()
    if not _table_exists(runtime, "runtime_metadata"):
        return hidden_short
    rows = runtime.read_all(
        "SELECT value FROM runtime_metadata WHERE key >= ? AND key < ?",
        (ALBUM_HIDDEN_KEY_PREFIX, ALBUM_HIDDEN_KEY_PREFIX[:-1] + ";"),
    )
    for row in rows:
        try:
            values = json.loads(row["value"])
        except (TypeError, ValueError):
            continue
        if isinstance(values, list):
            for item in values:
                if isinstance(item, str) and item:
                    hidden_short.add(hashlib.sha256(item.encode("utf-8")).hexdigest()[:12])
    return hidden_short


def _scan_three_stores(runtime, *, min_age_seconds: float = DEFAULT_ORPHAN_GRACE_SECONDS) -> dict[str, Any]:
    data_root = Path(runtime.data_root)
    grace = max(0.0, float(min_age_seconds))
    cutoff = time.time() - grace

    # Store 1: conversation-images
    conv_root = image_root(data_root)
    conv_referenced = _collect_live_conversation_image_names(runtime)
    conv_total_files = 0
    conv_total_bytes = 0
    conv_orphans: list[tuple[Path, int]] = []
    conv_hashes_on_disk: set[str] = set()
    if conv_root.is_dir():
        for rel, full in iter_files_under(conv_root):
            name = os.path.basename(full)
            if name.startswith("."):
                continue
            st = path_stat(full)
            if st is None:
                continue
            conv_total_files += 1
            conv_total_bytes += st.st_size
            if _MARKER_NAME_RE.fullmatch(name):
                conv_hashes_on_disk.add(name[:64])
            if name not in conv_referenced and (grace <= 0.0 or st.st_mtime < cutoff):
                conv_orphans.append((Path(full), st.st_size))

    # Store 2: generated-album
    album_total_files = 0
    album_total_bytes = 0
    album_hardlinked = 0
    album_duplicate_copy_bytes = 0
    album_orphans: list[tuple[Path, int]] = []
    hidden_short = _collect_hidden_short_ids(runtime)
    try:
        album_root = generated_album_root(data_root)
    except ValueError:
        album_root = None
    if album_root is not None and album_root.is_dir():
        for _rel, full in iter_files_under(album_root):
            name = os.path.basename(full)
            if name.startswith("."):
                continue
            st = path_stat(full)
            if st is None:
                continue
            album_total_files += 1
            album_total_bytes += st.st_size
            if getattr(st, "st_nlink", 1) > 1:
                album_hardlinked += 1
            else:
                album_duplicate_copy_bytes += st.st_size
            m = _SHORT_ID_SUFFIX_RE.search(Path(name).stem)
            if m and m.group(1) in hidden_short and (grace <= 0.0 or st.st_mtime < cutoff):
                album_orphans.append((Path(full), st.st_size))

    # Store 3: native_v2/media/images
    native_dir = _discover_native_image_dir(data_root)
    native_media_root = (native_dir / "media" / "images") if native_dir is not None else None
    native_total_files = 0
    native_total_bytes = 0
    native_dup_with_conv_bytes = 0
    native_orphans: list[tuple[Path, int]] = []
    if native_dir is not None and native_media_root is not None and native_media_root.is_dir():
        native_referenced = _collect_native_v2_referenced_rels(native_dir)
        for rel, full in iter_files_under(native_media_root):
            name = os.path.basename(full)
            if name.startswith("."):
                continue
            st = path_stat(full)
            if st is None:
                continue
            native_total_files += 1
            native_total_bytes += st.st_size
            if _MARKER_NAME_RE.fullmatch(name) and name[:64] in conv_hashes_on_disk:
                native_dup_with_conv_bytes += st.st_size
            if native_referenced is not None and rel not in native_referenced and (grace <= 0.0 or st.st_mtime < cutoff):
                native_orphans.append((Path(full), st.st_size))

    return {
        "conv_root": conv_root,
        "album_root": album_root,
        "native_media_root": native_media_root,
        "conv": {
            "total_files": conv_total_files,
            "total_bytes": conv_total_bytes,
            "orphans": conv_orphans,
        },
        "album": {
            "total_files": album_total_files,
            "total_bytes": album_total_bytes,
            "hardlinked_files": album_hardlinked,
            "duplicate_copy_bytes": album_duplicate_copy_bytes,
            "orphans": album_orphans,
        },
        "native": {
            "total_files": native_total_files,
            "total_bytes": native_total_bytes,
            "duplicate_with_conversation_bytes": native_dup_with_conv_bytes,
            "orphans": native_orphans,
        },
    }


def audit_three_image_stores(
    runtime,
    *,
    min_age_seconds: float = DEFAULT_ORPHAN_GRACE_SECONDS,
) -> dict[str, Any]:
    """Read-only 3-store disk usage, duplicate-copy, and orphan audit diagnostics."""
    scan = _scan_three_stores(runtime, min_age_seconds=min_age_seconds)
    conv_o_bytes = sum(s for _, s in scan["conv"]["orphans"])
    album_o_bytes = sum(s for _, s in scan["album"]["orphans"])
    native_o_bytes = sum(s for _, s in scan["native"]["orphans"])
    return {
        "stores": {
            "conversation_images": {
                "total_files": scan["conv"]["total_files"],
                "total_bytes": scan["conv"]["total_bytes"],
                "orphan_files": len(scan["conv"]["orphans"]),
                "orphan_bytes": conv_o_bytes,
            },
            "generated_album": {
                "total_files": scan["album"]["total_files"],
                "total_bytes": scan["album"]["total_bytes"],
                "hardlinked_files": scan["album"]["hardlinked_files"],
                "orphan_files": len(scan["album"]["orphans"]),
                "orphan_bytes": album_o_bytes,
            },
            "native_v2": {
                "total_files": scan["native"]["total_files"],
                "total_bytes": scan["native"]["total_bytes"],
                "duplicate_with_conversation_bytes": scan["native"]["duplicate_with_conversation_bytes"],
                "orphan_files": len(scan["native"]["orphans"]),
                "orphan_bytes": native_o_bytes,
            },
        },
        "totals": {
            "files": scan["conv"]["total_files"] + scan["album"]["total_files"] + scan["native"]["total_files"],
            "bytes": scan["conv"]["total_bytes"] + scan["album"]["total_bytes"] + scan["native"]["total_bytes"],
            "orphan_files": len(scan["conv"]["orphans"]) + len(scan["album"]["orphans"]) + len(scan["native"]["orphans"]),
            "orphan_bytes": conv_o_bytes + album_o_bytes + native_o_bytes,
            "duplicate_copy_bytes": (
                scan["album"]["duplicate_copy_bytes"] + scan["native"]["duplicate_with_conversation_bytes"]
            ),
        },
    }


def sweep_image_store_orphans(
    runtime,
    *,
    scope_key: str,
    min_age_seconds: float = DEFAULT_ORPHAN_GRACE_SECONDS,
    confirmation_token: str | None = None,
) -> dict[str, Any] | None:
    """Two-step confirmed orphan cleanup across all 3 image stores."""
    with _RETENTION_LOCK:
        scan = _scan_three_stores(runtime, min_age_seconds=min_age_seconds)
        all_orphans: list[tuple[str, Path, int]] = [
            *(("conversation_images", p, s) for p, s in scan["conv"]["orphans"]),
            *(("generated_album", p, s) for p, s in scan["album"]["orphans"]),
            *(("native_v2", p, s) for p, s in scan["native"]["orphans"]),
        ]
        total_bytes = sum(s for _, _, s in all_orphans)
        evidence = json.dumps(
            [scope_key, sorted((store, str(p), s) for store, p, s in all_orphans)],
            sort_keys=True,
        )
        token = hmac.digest(_ORPHAN_CONFIRMATION_KEY, evidence.encode("utf-8"), "sha256").hex()

        if confirmation_token is None:
            return {
                "mode": "preview",
                "confirmation_token": token if all_orphans else None,
                "orphan_files": len(all_orphans),
                "reclaimable_bytes": total_bytes,
                "stores": {
                    "conversation_images": {
                        "files": len(scan["conv"]["orphans"]),
                        "bytes": sum(s for _, s in scan["conv"]["orphans"]),
                    },
                    "generated_album": {
                        "files": len(scan["album"]["orphans"]),
                        "bytes": sum(s for _, s in scan["album"]["orphans"]),
                    },
                    "native_v2": {
                        "files": len(scan["native"]["orphans"]),
                        "bytes": sum(s for _, s in scan["native"]["orphans"]),
                    },
                },
            }

        if not all_orphans or not hmac.compare_digest(confirmation_token, token):
            return None

        # Re-verify live references right before unlinking.
        live_conv = _collect_live_conversation_image_names(runtime)
        native_dir = _discover_native_image_dir(Path(runtime.data_root))
        live_native = _collect_native_v2_referenced_rels(native_dir) if native_dir is not None else None
        native_media_root = (native_dir / "media" / "images") if native_dir is not None else None

        removed_by_store = {
            "conversation_images": {"files": 0, "bytes": 0},
            "generated_album": {"files": 0, "bytes": 0},
            "native_v2": {"files": 0, "bytes": 0},
        }
        for store_name, fpath, _ in all_orphans:
            if store_name == "conversation_images" and fpath.name in live_conv:
                continue
            if store_name == "native_v2" and live_native is not None and native_media_root is not None:
                try:
                    rel = fpath.relative_to(native_media_root).as_posix()
                except ValueError:
                    continue
                if rel in live_native:
                    continue
            st = path_stat(fpath)
            if st is None:
                continue
            if remove_file(fpath):
                removed_by_store[store_name]["files"] += 1
                removed_by_store[store_name]["bytes"] += st.st_size

        return {
            "mode": "cleaned",
            "removed_files": sum(v["files"] for v in removed_by_store.values()),
            "reclaimed_bytes": sum(v["bytes"] for v in removed_by_store.values()),
            "stores": removed_by_store,
        }


def _protected_hashes(runtime, *, today_iso: str) -> set[str]:
    protected: set[str] = set()
    if _table_exists(runtime, "reference_assets"):
        for row in runtime.read_all("SELECT content_hash FROM reference_assets WHERE state = 'active'", ()):
            h = str(row["content_hash"] or "").strip().lower()
            if _HEX64_RE.fullmatch(h):
                protected.add(h)
    if _table_exists(runtime, "runtime_metadata"):
        for row in runtime.read_all(
            "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
            (_DAILY_OUTFIT_META_PREFIX, _DAILY_OUTFIT_META_END),
        ):
            key = str(row["key"] or "")
            if key.rsplit(":", 1)[-1] != today_iso:
                continue
            try:
                doc = json.loads(row["value"])
            except (TypeError, ValueError):
                continue
            photo = doc.get("photo") if isinstance(doc, dict) else None
            if isinstance(photo, dict):
                h = str(photo.get("content_hash") or "").strip().lower()
                if _HEX64_RE.fullmatch(h):
                    protected.add(h)
    return protected


def evaluate_album_retention(
    runtime,
    *,
    owner: str,
    role_id: str | None,
    policy: AlbumRetentionPolicy,
    now: datetime,
    apply: bool = False,
) -> dict[str, Any]:
    """Evaluate (or apply) an opt-in age/count retention policy on one role's album copies.

    When ``policy.enabled`` is False (default) or both limits are 0, returns a strict
    no-op report without scanning or touching any files.
    """
    if not policy.enabled or (policy.max_age_days <= 0 and policy.max_images <= 0):
        return {
            "enabled": False,
            "mode": "noop",
            "eligible_files": 0,
            "reclaimable_bytes": 0,
            "skipped_protected": 0,
            "removed_files": 0,
            "reclaimed_bytes": 0,
        }

    data_root = Path(runtime.data_root)
    if not role_id:
        return {
            "enabled": True,
            "mode": "applied" if apply else "preview",
            "eligible_files": 0,
            "reclaimable_bytes": 0,
            "skipped_protected": 0,
            "removed_files": 0,
            "reclaimed_bytes": 0,
        }

    try:
        album_dir = role_album_dir(data_root, role_id, owner=owner)
    except ValueError:
        album_dir = None
    if album_dir is None or not album_dir.is_dir():
        return {
            "enabled": True,
            "mode": "applied" if apply else "preview",
            "eligible_files": 0,
            "reclaimable_bytes": 0,
            "skipped_protected": 0,
            "removed_files": 0,
            "reclaimed_bytes": 0,
        }

    now_utc = now.astimezone(timezone.utc) if now.tzinfo is not None else now.replace(tzinfo=timezone.utc)
    cutoff_ts = (now_utc - timedelta(days=policy.max_age_days)).timestamp() if policy.max_age_days > 0 else None
    protected = _protected_hashes(runtime, today_iso=now_utc.date().isoformat())

    entries: list[tuple[float, Path, int]] = []
    with os.scandir(fs_path(album_dir)) as it:
        for entry in it:
            if entry.name.startswith("."):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            entries.append((st.st_mtime, album_dir / entry.name, st.st_size))

    # Newest first so count-based retention keeps the latest ``max_images`` items.
    entries.sort(key=lambda item: (item[0], item[1].name), reverse=True)

    eligible: list[tuple[Path, int]] = []
    skipped_protected = 0
    kept_count = 0
    for mtime, fpath, size in entries:
        over_age = cutoff_ts is not None and mtime < cutoff_ts
        over_count = policy.max_images > 0 and kept_count >= policy.max_images
        if not over_age and not over_count:
            kept_count += 1
            continue
        # Never prune files whose content matches an active reference asset or today's outfit.
        file_hash = ""
        try:
            with open(fs_path(fpath), "rb") as stream:
                file_hash = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError:
            continue
        if file_hash in protected:
            skipped_protected += 1
            kept_count += 1
            continue
        eligible.append((fpath, size))

    reclaimable_bytes = sum(s for _, s in eligible)
    if not apply:
        return {
            "enabled": True,
            "mode": "preview",
            "eligible_files": len(eligible),
            "reclaimable_bytes": reclaimable_bytes,
            "skipped_protected": skipped_protected,
            "removed_files": 0,
            "reclaimed_bytes": 0,
        }

    removed_files = 0
    reclaimed_bytes = 0
    for fpath, _ in eligible:
        st = path_stat(fpath)
        if st is None:
            continue
        if remove_file(fpath):
            removed_files += 1
            reclaimed_bytes += st.st_size

    return {
        "enabled": True,
        "mode": "applied",
        "eligible_files": len(eligible),
        "reclaimable_bytes": reclaimable_bytes,
        "skipped_protected": skipped_protected,
        "removed_files": removed_files,
        "reclaimed_bytes": reclaimed_bytes,
    }
