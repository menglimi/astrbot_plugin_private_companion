"""Reference-counted physical purge for generated album images across all 3 media stores.

The plugin stores generated images across three locations:
1. ``<data_root>/media/conversation-images/`` (authoritative CAS store referenced by
   ``conversation_image_payloads`` and ``runtime_metadata`` entries);
2. ``<data_root>/media/generated-album/<role-dir>/`` (human-browsable role album copies);
3. ``<data_root>/extensions/image/native_v2/media/images/`` (native_v2 sidecar artifacts).

Purging uses a strict 2-step HMAC confirmation flow:
- Step 1 (``confirmation_token=None``): inspects all 3 stores, rejects images currently
  protected by active role reference assets or active daily-outfit records, computes exact
  reclaimable bytes and returns a short-lived HMAC ``confirmation_token``.
- Step 2 (``confirmation_token=<hex64>``): re-verifies the snapshot, writes non-destructive
  tombstones (``\\x00PCIMG1/purged:<sha256>``) into ``conversation_image_payloads`` so SQLite
  foreign keys stay intact, removes matching sidecar/external rows, and physically unlinks
  files ONLY when zero live references remain for their content hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
from typing import Any

from companion_v2.storage.fs_paths import fs_path, path_stat, remove_file
from companion_v2.storage.generated_album import (
    ALBUM_HIDDEN_KEY_PREFIX,
    album_short_id,
    role_album_dir,
)
from companion_v2.storage.image_payloads import (
    image_root,
    is_marker,
    is_purged_marker,
    marker_filename,
    marker_sha256,
    purged_marker,
)
from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile, apply_sidecar_pragmas


_ALBUM_PURGE_LOCK = Lock()
_ALBUM_PURGE_CONFIRMATION_KEY = secrets.token_bytes(32)
_NATIVE_IMAGE_FILE_MARKER = b"\x00PCNIMG1/"
_NATIVE_MARKER_REL_RE = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")
_MARKER_TEXT_RE = re.compile(r"\x00PCIMG1/([0-9a-f]{64}\.(?:png|jpg|webp|gif|bin))")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_SHORT_ID_SUFFIX_RE = re.compile(r"-([0-9a-f]{12})$")
_DAILY_OUTFIT_META_PREFIX = "role.daily_outfit.v1:"
_DAILY_OUTFIT_META_END = "role.daily_outfit.v1;"
_EXTERNAL_ALBUM_PREFIX = "external-generated-album.v1:"
_EXTERNAL_ALBUM_END = "external-generated-album.v1;"


@dataclass(frozen=True)
class PurgeCandidate:
    image_id: str
    content_hash: str | None
    marker_name: str | None
    payload_rows: tuple[tuple[str, str, int, int, bytes], ...] = ()
    external_meta_keys: tuple[str, ...] = ()
    daily_outfit_meta_keys: tuple[str, ...] = ()
    native_artifact_ids: tuple[str, ...] = ()


def discover_native_image_dir(data_root: Path) -> Path | None:
    """Locate the native_v2 image extension directory if ``native_image.sqlite3`` exists."""
    rt_root = Path(data_root)
    for candidate in (
        rt_root / "extensions" / "image" / "native_v2",
        rt_root.parent / "extensions" / "image" / "native_v2",
        rt_root / "native_extensions" / "image_native",
        rt_root / "image_native",
        rt_root.parent / "native_extensions" / "image_native",
        rt_root.parent / "image_native",
    ):
        if (candidate / "native_image.sqlite3").is_file():
            return candidate
    return None


def _table_exists(connection_or_runtime, table_name: str) -> bool:
    sql = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?"
    if hasattr(connection_or_runtime, "read_one"):
        return connection_or_runtime.read_one(sql, (table_name,)) is not None
    return connection_or_runtime.execute(sql, (table_name,)).fetchone() is not None


def _collect_protected_references(runtime, *, owner: str, today_iso: str | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Return ``(protected_hashes, protected_image_ids)`` mapping to human-readable reason codes."""
    protected_hashes: dict[str, str] = {}
    protected_ids: dict[str, str] = {}

    if _table_exists(runtime, "reference_assets"):
        rows = runtime.read_all(
            "SELECT content_hash, media_ref FROM reference_assets WHERE state = 'active'",
            (),
        )
        for row in rows:
            h = str(row["content_hash"] or "").strip().lower()
            if _HEX64_RE.fullmatch(h):
                protected_hashes[h] = "referenced_by_role_asset"
            media_ref = str(row["media_ref"] or "")
            # owned-ref:album:<sha256(image_id)>:<asset_id>
            if ":album:" in media_ref:
                parts = media_ref.split(":album:", 1)[1].split(":", 1)
                if parts and _HEX64_RE.fullmatch(parts[0].lower()):
                    protected_ids[parts[0].lower()] = "referenced_by_role_asset"

    if _table_exists(runtime, "runtime_metadata"):
        outfit_rows = runtime.read_all(
            "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
            (_DAILY_OUTFIT_META_PREFIX, _DAILY_OUTFIT_META_END),
        )
        for row in outfit_rows:
            key = str(row["key"] or "")
            local_date = key.rsplit(":", 1)[-1] if ":" in key else ""
            if today_iso and local_date != today_iso:
                continue
            try:
                doc = json.loads(row["value"])
            except (TypeError, ValueError):
                continue
            photo = doc.get("photo") if isinstance(doc, dict) else None
            if not isinstance(photo, dict):
                continue
            h = str(photo.get("content_hash") or "").strip().lower()
            if _HEX64_RE.fullmatch(h):
                protected_hashes.setdefault(h, "referenced_by_daily_outfit")
            if owner and local_date and _HEX64_RE.fullmatch(h):
                expected_id = f"wardrobe-outfit:{owner[:8].lower()}:{local_date}:{h[:8]}"
                protected_ids.setdefault(hashlib.sha256(expected_id.encode("utf-8")).hexdigest(), "referenced_by_daily_outfit")
    return protected_hashes, protected_ids


def _collect_live_conversation_image_refcounts(
    runtime,
    *,
    exclude_payload_keys: set[tuple[str, str, int, int]] = frozenset(),
    exclude_meta_keys: set[str] = frozenset(),
) -> dict[str, int]:
    """Count every remaining live reference to ``media/conversation-images/<name>``."""
    counts: dict[str, int] = {}

    if _table_exists(runtime, "conversation_image_payloads"):
        rows = runtime.read_all(
            "SELECT parent_id, parent_lineage, parent_revision, position, content FROM conversation_image_payloads",
            (),
        )
        for row in rows:
            pkey = (row["parent_id"], row["parent_lineage"], int(row["parent_revision"]), int(row["position"]))
            if pkey in exclude_payload_keys:
                continue
            name = marker_filename(row["content"])
            if name:
                counts[name] = counts.get(name, 0) + 1

    if _table_exists(runtime, "runtime_metadata"):
        meta_rows = runtime.read_all("SELECT key, value FROM runtime_metadata", ())
        for row in meta_rows:
            mkey = str(row["key"] or "")
            if mkey in exclude_meta_keys:
                continue
            val = row["value"]
            if not isinstance(val, str) or "PCIMG1/" not in val:
                continue
            for match in _MARKER_TEXT_RE.finditer(val):
                name = match.group(1)
                counts[name] = counts.get(name, 0) + 1
            # Also match JSON-escaped \u0000PCIMG1/<hash>.<ext> markers.
            if "\\u0000PCIMG1/" in val:
                for match in re.finditer(r"\\u0000PCIMG1/([0-9a-f]{64}\.(?:png|jpg|webp|gif|bin))", val):
                    name = match.group(1)
                    counts[name] = counts.get(name, 0) + 1
    return counts


def _resolve_candidate(
    runtime,
    context,
    *,
    owner: str,
    image_id: str,
    resolved_item=None,
) -> PurgeCandidate | None:
    """Locate authoritative rows across SQLite tables for one album ``image_id``."""
    content_hash: str | None = None
    marker_name: str | None = None
    payload_rows: list[tuple[str, str, int, int, bytes]] = []
    external_meta_keys: list[str] = []
    daily_outfit_meta_keys: list[str] = []
    native_artifact_ids: list[str] = []

    if resolved_item is not None and isinstance(getattr(resolved_item, "content", None), bytes) and resolved_item.content:
        content_hash = hashlib.sha256(resolved_item.content).hexdigest()

    if image_id.startswith("generated-image:"):
        parts = image_id.split(":", 2)
        if len(parts) == 3:
            invocation_id, raw_pos = parts[1], parts[2]
            try:
                position = int(raw_pos)
            except ValueError:
                position = -1
            if position >= 0 and _table_exists(runtime, "conversation_image_payloads"):
                # Match both legacy invocation manifests (`generated-image:<inv>`) and native tool manifests.
                like_pattern = f"%{invocation_id}%"
                rows = runtime.read_all(
                    """SELECT parent_id, parent_lineage, parent_revision, position, content
                       FROM conversation_image_payloads
                       WHERE position = ? AND (parent_id = ? OR parent_id LIKE ?)""",
                    (position, f"generated-image:{invocation_id}", like_pattern),
                )
                for row in rows:
                    raw = bytes(row["content"]) if isinstance(row["content"], (bytes, bytearray, memoryview)) else b""
                    if is_purged_marker(raw):
                        continue
                    fname = marker_filename(raw)
                    row_hash = marker_sha256(raw)
                    if not row_hash and raw and not is_marker(raw):
                        row_hash = hashlib.sha256(raw).hexdigest()
                    if content_hash and row_hash and row_hash != content_hash:
                        continue
                    if fname and not marker_name:
                        marker_name = fname
                    if row_hash and not content_hash:
                        content_hash = row_hash
                    payload_rows.append(
                        (row["parent_id"], row["parent_lineage"], int(row["parent_revision"]), int(row["position"]), raw)
                    )

    elif image_id.startswith("imgart_"):
        native_artifact_ids.append(image_id)
        # Also locate any conversation_image_payloads mirror sharing the same content hash if resolved.
        if content_hash and _table_exists(runtime, "conversation_image_payloads"):
            rows = runtime.read_all(
                "SELECT parent_id, parent_lineage, parent_revision, position, content FROM conversation_image_payloads",
                (),
            )
            for row in rows:
                raw = bytes(row["content"]) if isinstance(row["content"], (bytes, bytearray, memoryview)) else b""
                if is_purged_marker(raw):
                    continue
                if marker_sha256(raw) == content_hash:
                    fname = marker_filename(raw)
                    if fname and not marker_name:
                        marker_name = fname
                    payload_rows.append(
                        (row["parent_id"], row["parent_lineage"], int(row["parent_revision"]), int(row["position"]), raw)
                    )

    elif image_id.startswith("external-image:"):
        parts = image_id.split(":", 2)
        if len(parts) == 3 and _table_exists(runtime, "runtime_metadata"):
            hash_prefix = parts[2].lower()
            rows = runtime.read_all(
                "SELECT key, value FROM runtime_metadata WHERE key >= ? AND key < ?",
                (_EXTERNAL_ALBUM_PREFIX, _EXTERNAL_ALBUM_END),
            )
            for row in rows:
                try:
                    doc = json.loads(row["value"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(doc, dict):
                    continue
                doc_hash = str(doc.get("content_hash") or "").strip().lower()
                if doc_hash.startswith(hash_prefix):
                    doc_marker = doc.get("marker")
                    fname = marker_filename(doc_marker) if isinstance(doc_marker, str) else None
                    if fname and not marker_name:
                        marker_name = fname
                    if _HEX64_RE.fullmatch(doc_hash) and not content_hash:
                        content_hash = doc_hash
                    external_meta_keys.append(row["key"])

    elif image_id.startswith("wardrobe-outfit:"):
        parts = image_id.split(":", 3)
        if len(parts) == 4 and _table_exists(runtime, "runtime_metadata"):
            _, owner_prefix, local_date, hash_prefix = parts
            if owner[:8].lower() == owner_prefix.lower():
                key = f"{_DAILY_OUTFIT_META_PREFIX}{owner}:{local_date}"
                row = runtime.read_one("SELECT key, value FROM runtime_metadata WHERE key = ?", (key,))
                if row is not None:
                    try:
                        doc = json.loads(row["value"])
                    except (TypeError, ValueError):
                        doc = None
                    photo = doc.get("photo") if isinstance(doc, dict) else None
                    if isinstance(photo, dict):
                        doc_hash = str(photo.get("content_hash") or "").strip().lower()
                        if doc_hash.startswith(hash_prefix.lower()):
                            fname = marker_filename(photo.get("marker"))
                            if fname:
                                marker_name = fname
                            if _HEX64_RE.fullmatch(doc_hash):
                                content_hash = doc_hash
                            daily_outfit_meta_keys.append(key)

    if (
        not payload_rows
        and not external_meta_keys
        and not daily_outfit_meta_keys
        and not native_artifact_ids
        and content_hash is None
    ):
        return None
    return PurgeCandidate(
        image_id=image_id,
        content_hash=content_hash,
        marker_name=marker_name,
        payload_rows=tuple(payload_rows),
        external_meta_keys=tuple(external_meta_keys),
        daily_outfit_meta_keys=tuple(daily_outfit_meta_keys),
        native_artifact_ids=tuple(native_artifact_ids),
    )


def _find_album_copy_files(
    data_root: Path,
    *,
    role_id: str | None,
    owner: str | None,
    short_ids: set[str],
    content_hashes: set[str],
) -> list[tuple[Path, int]]:
    """Locate matching browsable copy files in ``media/generated-album/<role-dir>/``."""
    if not role_id:
        return []
    try:
        album_dir = role_album_dir(data_root, role_id, owner=owner)
    except ValueError:
        return []
    if not album_dir.is_dir():
        return []
    matches: list[tuple[Path, int]] = []
    seen_paths: set[Path] = set()
    try:
        with os.scandir(fs_path(album_dir)) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                candidate_path = album_dir / entry.name
                matched = False
                m = _SHORT_ID_SUFFIX_RE.search(Path(entry.name).stem)
                if m and m.group(1) in short_ids:
                    matched = True
                elif content_hashes:
                    try:
                        with open(fs_path(candidate_path), "rb") as stream:
                            file_hash = hashlib.file_digest(stream, "sha256").hexdigest()
                        if file_hash in content_hashes:
                            matched = True
                    except OSError:
                        pass
                if matched and candidate_path not in seen_paths:
                    seen_paths.add(candidate_path)
                    matches.append((candidate_path, st.st_size))
    except OSError:
        return []
    return matches


def _inspect_native_v2_targets(
    native_dir: Path | None,
    *,
    artifact_ids: set[str],
    content_hashes: set[str],
) -> tuple[list[str], list[tuple[Path, int]], set[str]]:
    """Inspect ``native_image.sqlite3`` to find matching artifacts & reclaimable ``media/images`` files."""
    if native_dir is None or (not artifact_ids and not content_hashes):
        return [], [], set()
    db_path = native_dir / "native_image.sqlite3"
    if not db_path.is_file():
        return [], [], set()
    media_root = native_dir / "media" / "images"
    profile = active_sqlite_tuning_profile()
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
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
            return [], [], set()
        rows = conn.execute("SELECT id, data FROM artifacts").fetchall()
    finally:
        conn.close()

    matched_ids: list[str] = []
    matched_rels: set[str] = set()
    remaining_rels: set[str] = set()

    for row in rows:
        art_id = str(row["id"])
        raw = bytes(row["data"]) if isinstance(row["data"], (bytes, bytearray, memoryview)) else b""
        rel: str | None = None
        row_hash: str | None = None
        if raw.startswith(_NATIVE_IMAGE_FILE_MARKER):
            try:
                candidate_rel = raw[len(_NATIVE_IMAGE_FILE_MARKER):].decode("ascii", errors="strict")
            except UnicodeDecodeError:
                candidate_rel = ""
            if _NATIVE_MARKER_REL_RE.match(candidate_rel):
                rel = candidate_rel
                row_hash = candidate_rel.split("/", 1)[1][:64]
        elif raw:
            row_hash = hashlib.sha256(raw).hexdigest()

        is_target = art_id in artifact_ids or (row_hash is not None and row_hash in content_hashes)
        if is_target:
            matched_ids.append(art_id)
            if rel:
                matched_rels.add(rel)
        elif rel:
            remaining_rels.add(rel)

    reclaimable_files: list[tuple[Path, int]] = []
    for rel in sorted(matched_rels - remaining_rels):
        full = media_root / rel
        st = path_stat(full)
        if st is not None:
            reclaimable_files.append((full, st.st_size))
    return sorted(set(matched_ids)), reclaimable_files, (matched_rels - remaining_rels)


def _execute_native_v2_purge(
    native_dir: Path | None,
    *,
    artifact_ids: list[str],
    expected_rels: set[str],
) -> tuple[int, int, int]:
    """Delete targeted ``artifacts`` rows and unlink unreferenced ``media/images`` files."""
    if native_dir is None or not artifact_ids:
        return 0, 0, 0
    db_path = native_dir / "native_image.sqlite3"
    if not db_path.is_file():
        return 0, 0, 0
    media_root = native_dir / "media" / "images"
    profile = active_sqlite_tuning_profile()
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    remaining_rels: set[str] = set()
    removed_artifacts = 0
    try:
        apply_sidecar_pragmas(
            conn,
            profile=profile,
            enable_wal=False,
            read_only=False,
            busy_timeout_ms=5000,
            foreign_keys=True,
        )
        if not _table_exists(conn, "artifacts"):
            return 0, 0, 0
        conn.execute("BEGIN IMMEDIATE")
        placeholders = ",".join("?" for _ in artifact_ids)
        cur = conn.execute(f"DELETE FROM artifacts WHERE id IN ({placeholders})", tuple(artifact_ids))
        removed_artifacts = int(cur.rowcount or 0)
        for row in conn.execute("SELECT data FROM artifacts"):
            raw = bytes(row["data"]) if isinstance(row["data"], (bytes, bytearray, memoryview)) else b""
            if raw.startswith(_NATIVE_IMAGE_FILE_MARKER):
                try:
                    rel = raw[len(_NATIVE_IMAGE_FILE_MARKER):].decode("ascii", errors="strict")
                except UnicodeDecodeError:
                    continue
                if _NATIVE_MARKER_REL_RE.match(rel):
                    remaining_rels.add(rel)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    removed_files = 0
    reclaimed_bytes = 0
    for rel in sorted(expected_rels - remaining_rels):
        full = media_root / rel
        st = path_stat(full)
        if st is None:
            continue
        if remove_file(full):
            removed_files += 1
            reclaimed_bytes += st.st_size
    return removed_artifacts, removed_files, reclaimed_bytes


def preview_or_purge_album_images(
    runtime,
    context,
    *,
    owner: str,
    role_id: str | None,
    scope_key: str,
    image_ids: list[str],
    resolver=None,
    at: datetime | None = None,
    confirmation_token: str | None = None,
) -> dict[str, Any] | None:
    """Two-step confirmed physical purge across all 3 image stores with ref-count GC.

    Returns ``None`` when ``confirmation_token`` is provided but stale/mismatched.
    """
    data_root = Path(runtime.data_root)
    today_iso = at.date().isoformat() if isinstance(at, datetime) else None

    with _ALBUM_PURGE_LOCK:
        protected_hashes, protected_id_hashes = _collect_protected_references(
            runtime, owner=owner, today_iso=today_iso,
        )
        candidates: list[PurgeCandidate] = []
        protected: list[dict[str, str]] = []
        missing_ids: list[str] = []

        for image_id in image_ids:
            id_hash = hashlib.sha256(image_id.encode("utf-8")).hexdigest()
            if id_hash in protected_id_hashes:
                protected.append({"image_id": image_id, "reason": protected_id_hashes[id_hash]})
                continue
            resolved_item = None
            if callable(resolver):
                try:
                    resolved_item = resolver(image_id)
                except Exception:
                    resolved_item = None
            cand = _resolve_candidate(runtime, context, owner=owner, image_id=image_id, resolved_item=resolved_item)
            if cand is None:
                missing_ids.append(image_id)
                continue
            if cand.content_hash and cand.content_hash in protected_hashes:
                protected.append({"image_id": image_id, "reason": protected_hashes[cand.content_hash]})
                continue
            candidates.append(cand)

        exclude_payload_keys = {
            (p[0], p[1], p[2], p[3])
            for cand in candidates
            for p in cand.payload_rows
        }
        exclude_meta_keys = {
            *(k for cand in candidates for k in cand.external_meta_keys),
            *(k for cand in candidates for k in cand.daily_outfit_meta_keys),
        }
        remaining_conv_refs = _collect_live_conversation_image_refcounts(
            runtime,
            exclude_payload_keys=exclude_payload_keys,
            exclude_meta_keys=exclude_meta_keys,
        )

        # Store 1: conversation-images files that reach ref-count 0.
        candidate_marker_names: set[str] = set()
        for cand in candidates:
            if cand.marker_name:
                candidate_marker_names.add(cand.marker_name)
            for row in cand.payload_rows:
                fname = marker_filename(row[4])
                if fname:
                    candidate_marker_names.add(fname)

        conv_root = image_root(data_root)
        conv_unlink_files: list[tuple[Path, int]] = []
        conv_shared_retained = 0
        for fname in sorted(candidate_marker_names):
            if remaining_conv_refs.get(fname, 0) > 0:
                conv_shared_retained += 1
                continue
            fpath = conv_root / fname
            st = path_stat(fpath)
            if st is not None:
                conv_unlink_files.append((fpath, st.st_size))

        # Store 2: generated-album role folder copies.
        short_ids = {album_short_id(cand.image_id) for cand in candidates}
        content_hashes = {cand.content_hash for cand in candidates if cand.content_hash}
        album_copy_files = _find_album_copy_files(
            data_root,
            role_id=role_id,
            owner=owner,
            short_ids=short_ids,
            content_hashes=content_hashes,
        )

        # Store 3: native_v2 sidecar artifacts + media/images.
        native_dir = discover_native_image_dir(data_root)
        explicit_native_ids = {aid for cand in candidates for aid in cand.native_artifact_ids}
        native_artifact_ids, native_files, native_rels = _inspect_native_v2_targets(
            native_dir,
            artifact_ids=explicit_native_ids,
            content_hashes=content_hashes,
        )

        conv_bytes = sum(size for _, size in conv_unlink_files)
        album_bytes = sum(size for _, size in album_copy_files)
        native_bytes = sum(size for _, size in native_files)
        total_bytes = conv_bytes + album_bytes + native_bytes
        purgeable_ids = [cand.image_id for cand in candidates]

        evidence = json.dumps(
            [
                scope_key,
                sorted(purgeable_ids),
                sorted(content_hashes),
                sorted(str(p) for p, _ in conv_unlink_files),
                sorted(str(p) for p, _ in album_copy_files),
                sorted(native_artifact_ids),
                total_bytes,
            ],
            sort_keys=True,
        )
        token = hmac.digest(_ALBUM_PURGE_CONFIRMATION_KEY, evidence.encode("utf-8"), "sha256").hex()

        if confirmation_token is None:
            return {
                "mode": "preview",
                "confirmation_token": token if purgeable_ids else None,
                "purgeable_ids": purgeable_ids,
                "protected": protected,
                "missing_ids": missing_ids,
                "reclaimable_bytes": total_bytes,
                "stores": {
                    "conversation_images": {
                        "files": len(conv_unlink_files),
                        "bytes": conv_bytes,
                        "shared_retained": conv_shared_retained,
                    },
                    "generated_album": {
                        "files": len(album_copy_files),
                        "bytes": album_bytes,
                    },
                    "native_v2": {
                        "artifacts": len(native_artifact_ids),
                        "files": len(native_files),
                        "bytes": native_bytes,
                    },
                },
            }

        if not purgeable_ids or not hmac.compare_digest(confirmation_token, token):
            return None

        # Step 2: Execute transactional tombstone + metadata cleanup + 3-store physical unlink.
        tombstoned_rows = 0
        with runtime.transaction() as connection:
            for cand in candidates:
                for parent_id, parent_lineage, parent_revision, position, raw in cand.payload_rows:
                    sha = marker_sha256(raw) or cand.content_hash or hashlib.sha256(raw).hexdigest()
                    marker = purged_marker(sha)
                    cur = connection.execute(
                        """UPDATE conversation_image_payloads SET content = ?
                           WHERE parent_id = ? AND parent_lineage = ? AND parent_revision = ? AND position = ?""",
                        (marker, parent_id, parent_lineage, parent_revision, position),
                    )
                    tombstoned_rows += int(cur.rowcount or 0)
                for mkey in cand.external_meta_keys:
                    connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (mkey,))
                for mkey in cand.daily_outfit_meta_keys:
                    row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (mkey,)).fetchone()
                    if row is not None:
                        try:
                            doc = json.loads(row["value"])
                        except (TypeError, ValueError):
                            doc = None
                        if isinstance(doc, dict) and "photo" in doc:
                            doc.pop("photo", None)
                            connection.execute(
                                "UPDATE runtime_metadata SET value = ? WHERE key = ?",
                                (json.dumps(doc, ensure_ascii=False, separators=(",", ":")), mkey),
                            )

            # Mark purged IDs hidden in gallery metadata so UI projections vanish cleanly.
            hidden_key = ALBUM_HIDDEN_KEY_PREFIX + context.key
            hrow = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (hidden_key,)).fetchone()
            try:
                hidden = set(json.loads(hrow["value"])) if hrow is not None else set()
            except (TypeError, ValueError):
                hidden = set()
            hidden.update(purgeable_ids)
            connection.execute(
                "INSERT INTO runtime_metadata(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (hidden_key, json.dumps(sorted(hidden), ensure_ascii=True, separators=(",", ":"))),
            )

        # Post-commit ref-count re-check before unlinking any conversation-images file.
        post_refs = _collect_live_conversation_image_refcounts(runtime)
        conv_removed_files = 0
        conv_reclaimed_bytes = 0
        for fpath, expected_size in conv_unlink_files:
            if post_refs.get(fpath.name, 0) > 0:
                continue
            st = path_stat(fpath)
            if st is None:
                continue
            if remove_file(fpath):
                conv_removed_files += 1
                conv_reclaimed_bytes += st.st_size

        # Remove matching browsable copies in generated-album.
        album_removed_files = 0
        album_reclaimed_bytes = 0
        for fpath, _ in album_copy_files:
            st = path_stat(fpath)
            if st is None:
                continue
            if remove_file(fpath):
                album_removed_files += 1
                album_reclaimed_bytes += st.st_size

        # Remove targeted native_v2 artifacts & unreferenced media/images files.
        native_removed_artifacts, native_removed_files, native_reclaimed_bytes = _execute_native_v2_purge(
            native_dir,
            artifact_ids=native_artifact_ids,
            expected_rels=native_rels,
        )

        return {
            "mode": "purged",
            "purged_ids": purgeable_ids,
            "tombstoned_rows": tombstoned_rows,
            "protected": protected,
            "missing_ids": missing_ids,
            "reclaimed_bytes": conv_reclaimed_bytes + album_reclaimed_bytes + native_reclaimed_bytes,
            "stores": {
                "conversation_images": {
                    "files": conv_removed_files,
                    "bytes": conv_reclaimed_bytes,
                    "shared_retained": conv_shared_retained,
                },
                "generated_album": {
                    "files": album_removed_files,
                    "bytes": album_reclaimed_bytes,
                },
                "native_v2": {
                    "artifacts": native_removed_artifacts,
                    "files": native_removed_files,
                    "bytes": native_reclaimed_bytes,
                },
            },
        }
