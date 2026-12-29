"""V2-only semantic catalog. Originals are versioned; vectors are disposable."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import struct
import tempfile
import threading
import time
import weakref

try:
    import numpy as _NP
except Exception:  # pragma: no cover - optional acceleration
    _NP = None

from companion_v2.execution.models import TaskError, digest, encode
from companion_v2.storage.image_payloads import image_extension
from companion_v2.storage.sqlite_tuning import active_sqlite_tuning_profile, apply_sidecar_pragmas


VECTOR_BLOB_MAGIC = b"F16\x00"
REACTION_FILE_MARKER = b"\x00PCREACT1/"
_REACTION_MARKER_RE = re.compile(r"^[0-9a-f]{2}/[0-9a-f]{64}\.(?:png|jpg|webp|gif|bin)$")


def encode_vector_blob(vector) -> bytes:
    """Pack a finite embedding vector as a compact little-endian float16 BLOB."""
    if _NP is not None:
        arr = _NP.asarray(vector, dtype="<f2")
        return VECTOR_BLOB_MAGIC + arr.tobytes()
    return VECTOR_BLOB_MAGIC + struct.pack("<" + "e" * len(vector), *vector)


def _coerce_f32_sequence(values):
    if not isinstance(values, (list, tuple)) or not values:
        return None
    if _NP is not None:
        try:
            arr = _NP.asarray(values, dtype=_NP.float32)
        except (TypeError, ValueError):
            return None
        if arr.ndim != 1 or not _NP.all(_NP.isfinite(arr)):
            return None
        return arr
    try:
        converted = tuple(float(v) for v in values)
    except (TypeError, ValueError):
        return None
    if any(not math.isfinite(v) for v in converted):
        return None
    return converted


def decode_vector_f32(raw):
    """Decode either a float16 BLOB or legacy JSON vector into a float32 array or tuple."""
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray, memoryview)):
        mv = memoryview(raw)
        if len(mv) >= 4 and mv[:4].tobytes() == VECTOR_BLOB_MAGIC:
            payload = mv[4:]
            if len(payload) == 0 or len(payload) % 2 != 0:
                return None
            if _NP is not None:
                arr = _NP.frombuffer(payload, dtype="<f2").astype(_NP.float32)
                return arr if _NP.all(_NP.isfinite(arr)) else None
            count = len(payload) // 2
            values = struct.unpack("<" + "e" * count, payload)
            return values if all(math.isfinite(v) for v in values) else None
        try:
            values = json.loads(bytes(mv).decode("utf-8"))
        except (TypeError, ValueError, UnicodeDecodeError):
            return None
        return _coerce_f32_sequence(values)
    if isinstance(raw, str):
        try:
            values = json.loads(raw)
        except (TypeError, ValueError):
            return None
        return _coerce_f32_sequence(values)
    if _NP is not None and isinstance(raw, _NP.ndarray):
        try:
            arr = raw.astype(_NP.float32, copy=False)
        except (TypeError, ValueError):
            return None
        if arr.ndim != 1 or arr.size == 0 or not _NP.all(_NP.isfinite(arr)):
            return None
        return arr
    if isinstance(raw, (list, tuple)):
        return _coerce_f32_sequence(raw)
    return None


def decode_vector_tuple(raw) -> tuple[float, ...] | None:
    """Decode a stored semantic vector (float16 BLOB or legacy JSON) into a Python tuple."""
    decoded = decode_vector_f32(raw)
    if decoded is None:
        return None
    if _NP is not None and isinstance(decoded, _NP.ndarray):
        return tuple(decoded.tolist())
    return tuple(float(v) for v in decoded)


def batch_semantic_dots(query_vector, candidate_vectors):
    """Compute dot products between *query_vector* and decoded candidate vectors.

    *candidate_vectors* is a sequence of ``(index, raw_or_vector)`` pairs.
    Returns ``{index: float_cosine}`` using NumPy ``float32`` matrix multiply
    when available, with pure-Python fallback.
    """
    if not candidate_vectors or not query_vector:
        return {}
    dims = len(query_vector)
    np = _NP
    if np is not None:
        valid_indices = []
        f16_blobs = []
        fallback_rows = []
        for idx, raw in candidate_vectors:
            if isinstance(raw, (bytes, bytearray, memoryview)):
                mv = memoryview(raw)
                if len(mv) == 4 + dims * 2 and mv[:4].tobytes() == VECTOR_BLOB_MAGIC:
                    valid_indices.append(idx)
                    f16_blobs.append(bytes(mv[4:]))
                    continue
            if isinstance(raw, np.ndarray) and raw.dtype == np.float32:
                if raw.ndim == 1 and raw.shape[0] == dims and np.all(np.isfinite(raw)):
                    fallback_rows.append((idx, raw))
                continue
            arr = decode_vector_f32(raw)
            if arr is not None and arr.ndim == 1 and arr.shape[0] == dims:
                fallback_rows.append((idx, arr))
        q_vec = np.asarray(query_vector, dtype=np.float32)
        results = {}
        if f16_blobs:
            mat = np.frombuffer(b"".join(f16_blobs), dtype="<f2").reshape(len(f16_blobs), dims).astype(np.float32)
            scores = mat @ q_vec
            for idx, score in zip(valid_indices, scores.tolist()):
                if math.isfinite(score):
                    results[idx] = float(score)
        if fallback_rows:
            mat = np.vstack([arr for _, arr in fallback_rows]).astype(np.float32, copy=False)
            scores = mat @ q_vec
            for (idx, _), score in zip(fallback_rows, scores.tolist()):
                if math.isfinite(score):
                    results[idx] = float(score)
        return results

    results = {}
    for idx, raw in candidate_vectors:
        vec = decode_vector_tuple(raw)
        if vec is not None and len(vec) == dims:
            score = sum(a * b for a, b in zip(query_vector, vec))
            if math.isfinite(score):
                results[idx] = float(score)
    return results


DEFAULTS = {"enabled": True, "embedding_provider": "", "rerank_provider": "", "analysis_provider": "",
            "vision_review_provider": "", "vision_review_fallback_provider": "",
            "vision_review_engine": "auto",
            "memory_enabled": True, "reactions_enabled": True,
            "reactions_private_enabled": True, "reactions_group_enabled": False,
            "reactions_collection_private_enabled": False, "reactions_collection_group_enabled": False,
            "reactions_collection_private_probability": 0.1, "reactions_collection_group_probability": 0.1,
            "reactions_collection_mode": "automatic",
            "reactions_dedup_mode": "perceptual",
            "reactions_proactive_enabled": False,
            "reactions_max_active_limit": 0,
            "reactions_eviction_grace_days": 14,
            "reactions_trigger_probability": 0.2, "reactions_cooldown_seconds": 180,
            "reactions_delivery_mode": "separate_after", "reactions_image_format": "image",
            "slang_enabled": True,
            "slang_learning": True, "slang_web_search_enabled": False,
            "slang_contrast_filter_enabled": True,
            "slang_statistical_ngrams_enabled": True,
            "slang_auto_context_match_enabled": True,
            "slang_web_search_candidates": 4, "slang_web_search_results": 2,
            "vision_review": True, "timeout_seconds": 8,
            "analysis_timeout_seconds": 30, "vision_review_timeout_seconds": 15,
            "batch_size": 24, "learning_interval_seconds": 21600}
LEGACY_LEARNING_INTERVAL_DEFAULT = 900
INTEGER_LIMITS = {"timeout_seconds": (1, 30), "analysis_timeout_seconds": (5, 120),
                  "vision_review_timeout_seconds": (3, 60), "batch_size": (1, 64),
                  "learning_interval_seconds": (60, 86400), "slang_web_search_candidates": (1, 12),
                  "slang_web_search_results": (1, 5), "reactions_cooldown_seconds": (0, 3600),
                  "reactions_max_active_limit": (0, 5000), "reactions_eviction_grace_days": (0, 365)}
COLLECTION_FILTERS = frozenset(("all", "awaiting_confirmation", "enabled", "disabled", "pending_analysis"))
_SECRET_LIKE_RE = re.compile(
    r"(?:sk-[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._~+/=-]+|https?://\S+|data:image/\S+)",
    re.IGNORECASE,
)


def sanitize_collection_detail(detail):
    """Return a short, control-free, secret-redacted diagnostic detail or None."""
    if type(detail) is not str:
        return None
    cleaned = "".join(ch if ord(ch) >= 32 else " " for ch in detail)
    cleaned = _SECRET_LIKE_RE.sub("[redacted]", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned[:160] if cleaned else None
PROBABILITY_FIELDS = frozenset(("reactions_trigger_probability", "reactions_collection_private_probability",
                               "reactions_collection_group_probability"))
VISION_REVIEW_ENGINES = ("auto", "decision_multimodal", "vlm", "decision_text")
SETTING_OPTIONS = {
    "reactions_collection_mode": ("automatic", "confirm"),
    "reactions_dedup_mode": ("perceptual", "exact_only"),
    "reactions_delivery_mode": ("separate_after", "same_message", "separate_before"),
    "reactions_image_format": ("image", "qq_emoji"),
    "vision_review_engine": VISION_REVIEW_ENGINES,
}


class SemanticStore:
    BUSY_TIMEOUT_MS = 5000

    def __init__(self, root, *, profile=None, persistent_reader: bool = False):
        self.root = Path(root)
        self.path = self.root / "semantic-catalog.sqlite3"
        self._explicit_profile = profile
        self._persistent_reader = bool(persistent_reader)
        self._read_lock = threading.RLock()
        self._read_conn: sqlite3.Connection | None = None
        self._read_finalizer = None
        self._write_epoch = 0
        self._settings_cache_key = None
        self._settings_cache_value = None
        self._closed = False
        is_new = not self.path.exists()
        with self.db(enable_wal=True, set_incremental_vacuum=is_new) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9):
                raise ValueError("unsupported semantic catalog version")
            db.execute("""CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, payload TEXT NOT NULL,
                explicit TEXT NOT NULL DEFAULT '[]')""")
            if version < 5:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(settings)")}
                if "explicit" not in columns:
                    db.execute("ALTER TABLE settings ADD COLUMN explicit TEXT NOT NULL DEFAULT '[]'")
                    row = db.execute("SELECT payload FROM settings WHERE id=1").fetchone()
                    if row is not None:
                        configured = json.loads(row["payload"])
                        db.execute("UPDATE settings SET explicit=? WHERE id=1",
                                   (encode(sorted(configured)),))
            db.execute("INSERT OR IGNORE INTO settings(id, revision, payload, explicit) VALUES (1, 0, '{}', '[]')")
            db.execute("""CREATE TABLE IF NOT EXISTS items (
                owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                payload TEXT NOT NULL, content BLOB, enabled INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY(owner, kind, id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS vectors (
                owner TEXT NOT NULL, kind TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                model TEXT NOT NULL, hash TEXT NOT NULL, vector TEXT NOT NULL,
                PRIMARY KEY(owner, kind, id, model))""")
            db.execute("""CREATE TABLE IF NOT EXISTS offers (
                batch TEXT NOT NULL, call TEXT NOT NULL, owner TEXT NOT NULL, payload TEXT NOT NULL,
                PRIMARY KEY(batch, call))""")
            db.execute("CREATE TABLE IF NOT EXISTS learning (owner TEXT PRIMARY KEY, checked_at REAL NOT NULL, retry_after REAL NOT NULL DEFAULT 0)")
            if version < 7:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(learning)")}
                if "retry_after" not in columns:
                    db.execute("ALTER TABLE learning ADD COLUMN retry_after REAL NOT NULL DEFAULT 0")
            db.execute("""CREATE TABLE IF NOT EXISTS slang_candidate_events (
                owner TEXT NOT NULL, event_key TEXT NOT NULL, observed_at REAL NOT NULL,
                PRIMARY KEY(owner, event_key))""")
            db.execute("""CREATE TABLE IF NOT EXISTS slang_candidates (
                owner TEXT NOT NULL, term TEXT NOT NULL, occurrences INTEGER NOT NULL,
                last_seen REAL NOT NULL, PRIMARY KEY(owner, term))""")
            db.execute("CREATE TABLE IF NOT EXISTS uses (owner TEXT, id TEXT, batch TEXT, used_at REAL, PRIMARY KEY(owner,id,batch))")
            db.execute("CREATE TABLE IF NOT EXISTS reaction_frames (owner TEXT, id TEXT, position INTEGER, content BLOB NOT NULL, PRIMARY KEY(owner,id,position))")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_preferences (
                owner TEXT NOT NULL, actor TEXT NOT NULL, auto_disabled INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(owner,actor))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_affinity (
                owner TEXT NOT NULL, actor TEXT NOT NULL, id TEXT NOT NULL, score INTEGER NOT NULL DEFAULT 0,
                positive_count INTEGER NOT NULL DEFAULT 0, negative_count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(owner,actor,id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_deliveries (
                owner TEXT NOT NULL, actor TEXT NOT NULL, batch TEXT NOT NULL, id TEXT NOT NULL,
                delivered_at REAL NOT NULL, feedback_event TEXT, feedback_signal TEXT,
                PRIMARY KEY(owner,id,batch))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_inputs (
                owner TEXT NOT NULL, event_key TEXT NOT NULL, actor TEXT NOT NULL,
                received_at REAL, signal TEXT,
                PRIMARY KEY(owner,event_key))""")
            if version < 3:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(reaction_inputs)")}
                for column, kind in (("received_at", "REAL"), ("signal", "TEXT")):
                    if column not in columns:
                        db.execute(f"ALTER TABLE reaction_inputs ADD COLUMN {column} {kind}")
            db.execute("CREATE INDEX IF NOT EXISTS items_owner_kind_enabled_idx ON items(owner,kind,enabled,id,revision)")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_inputs_feedback ON reaction_inputs(owner,actor,received_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_turns (
                batch TEXT PRIMARY KEY, owner TEXT NOT NULL, actor TEXT NOT NULL,
                explicit_request INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_collection_runs (
                owner TEXT NOT NULL, run_key TEXT NOT NULL, scope TEXT NOT NULL,
                status TEXT NOT NULL, code TEXT, item_id TEXT, updated_at REAL NOT NULL,
                detail TEXT,
                PRIMARY KEY(owner,run_key))""")
            run_columns = {row["name"] for row in db.execute("PRAGMA table_info(reaction_collection_runs)")}
            if "detail" not in run_columns:
                db.execute("ALTER TABLE reaction_collection_runs ADD COLUMN detail TEXT")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_collection_recent ON reaction_collection_runs(owner,updated_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_collection_totals (
                owner TEXT NOT NULL, scope TEXT NOT NULL, status TEXT NOT NULL, count INTEGER NOT NULL,
                PRIMARY KEY(owner,scope,status))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_owner_migrations (
                source_owner TEXT NOT NULL, target_owner TEXT NOT NULL,
                PRIMARY KEY(source_owner,target_owner))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_fingerprints (
                owner_key TEXT NOT NULL,
                item_id TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                phash TEXT NOT NULL,
                dhash TEXT NOT NULL,
                thumb64_rgb BLOB NOT NULL,
                aspect_ratio REAL NOT NULL,
                is_animated INTEGER NOT NULL DEFAULT 0,
                keyframe_hashes_json TEXT NOT NULL DEFAULT '[]',
                updated_at REAL NOT NULL,
                PRIMARY KEY(owner_key, item_id))""")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_fingerprints_owner_sha ON reaction_fingerprints(owner_key, sha256)")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_dedup_tombstones (
                owner_key TEXT NOT NULL,
                fingerprint_key TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                phash TEXT NOT NULL,
                dhash TEXT NOT NULL,
                thumb64_rgb BLOB NOT NULL,
                aspect_ratio REAL NOT NULL DEFAULT 1.0,
                is_animated INTEGER NOT NULL DEFAULT 0,
                keyframe_hashes_json TEXT NOT NULL DEFAULT '[]',
                reason TEXT NOT NULL,
                expires_at REAL,
                created_at REAL NOT NULL,
                PRIMARY KEY(owner_key, fingerprint_key))""")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_dedup_tombstones_owner_sha ON reaction_dedup_tombstones(owner_key, sha256)")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_dedup_tombstones_expires ON reaction_dedup_tombstones(owner_key, expires_at)")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_dedup_ignored_pairs (
                owner_key TEXT NOT NULL,
                left_id TEXT NOT NULL,
                right_id TEXT NOT NULL,
                created_at REAL NOT NULL,
                PRIMARY KEY(owner_key, left_id, right_id))""")
            db.execute("""CREATE TABLE IF NOT EXISTS reaction_lifecycle (
                owner TEXT NOT NULL,
                id TEXT NOT NULL,
                locked INTEGER NOT NULL DEFAULT 0,
                archived_reason TEXT NOT NULL DEFAULT '',
                archived_at REAL,
                created_at REAL NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0,
                PRIMARY KEY(owner, id))""")
            db.execute("CREATE INDEX IF NOT EXISTS reaction_lifecycle_owner_locked ON reaction_lifecycle(owner, locked)")
            # Keep user_version=9 for 100% painless forward/rollback compatibility
            # (reaction_lifecycle is strictly additive via CREATE TABLE IF NOT EXISTS).
            if version < 9:
                db.execute("PRAGMA user_version=9")
            row = db.execute("SELECT revision, payload, explicit FROM settings WHERE id=1").fetchone()
            configured = json.loads(row["payload"])
            explicit = set(json.loads(row["explicit"]))
            if ("learning_interval_seconds" not in explicit
                    and configured.get("learning_interval_seconds") == LEGACY_LEARNING_INTERVAL_DEFAULT):
                configured["learning_interval_seconds"] = DEFAULTS["learning_interval_seconds"]
                db.execute("UPDATE settings SET revision=revision+1,payload=? WHERE id=1 AND revision=?",
                           (encode(configured), row["revision"]))

    @property
    def _profile(self):
        return self._explicit_profile or active_sqlite_tuning_profile()

    @property
    def reaction_media_root(self) -> Path:
        return self.root / "media" / "reactions"

    @staticmethod
    def is_reaction_file_marker(value) -> bool:
        return isinstance(value, (bytes, bytearray, memoryview)) and bytes(value).startswith(REACTION_FILE_MARKER)

    def _store_reaction_bytes(self, content: bytes, *, mime_type: str = "") -> bytes:
        from .fs_paths import atomic_write_bytes

        raw = bytes(content)
        if not raw or self.is_reaction_file_marker(raw):
            return raw
        digest_hex = hashlib.sha256(raw).hexdigest()
        ext = image_extension(raw, mime_type)
        rel = f"{digest_hex[:2]}/{digest_hex}{ext}"
        target = self.reaction_media_root / digest_hex[:2] / f"{digest_hex}{ext}"
        atomic_write_bytes(target, raw, prefix=".react-", suffix=".tmp")
        return REACTION_FILE_MARKER + rel.encode("ascii")

    def _load_reaction_bytes(self, value):
        from .fs_paths import read_file_bytes

        if value is None:
            return None
        if isinstance(value, (bytearray, memoryview)):
            value = bytes(value)
        if not isinstance(value, bytes) or not self.is_reaction_file_marker(value):
            return value
        try:
            rel = value[len(REACTION_FILE_MARKER):].decode("ascii", errors="strict")
        except UnicodeDecodeError as error:
            raise TaskError("reaction_media_corrupt", "reaction media marker is invalid") from error
        if not _REACTION_MARKER_RE.match(rel):
            raise TaskError("reaction_media_corrupt", "reaction media marker is invalid")
        path = self.reaction_media_root / rel
        try:
            return read_file_bytes(path)
        except OSError as error:
            raise TaskError("reaction_media_missing", "reaction media file is unavailable") from error

    _METADATA_COLUMNS = "owner, kind, id, revision, payload, enabled"

    def _decode_item_row(self, row, *, include_content: bool = True) -> dict:
        record = dict(row)
        record.pop("_rowid", None)
        record["payload"] = json.loads(record["payload"])
        if not include_content:
            record["content"] = None
        elif record.get("content") is not None and self.is_reaction_file_marker(record["content"]):
            record["content"] = self._load_reaction_bytes(record["content"])
        return record

    @staticmethod
    def _close_connection_quietly(conn) -> None:
        if conn is None:
            return
        try:
            conn.close()
        except Exception:
            pass

    def _close_read_conn_unlocked(self) -> None:
        finalizer = self._read_finalizer
        self._read_finalizer = None
        if finalizer is not None:
            try:
                finalizer.detach()
            except Exception:
                pass
        conn = self._read_conn
        self._read_conn = None
        self._close_connection_quietly(conn)

    def _get_read_conn_unlocked(self) -> sqlite3.Connection:
        conn = self._read_conn
        if conn is not None:
            return conn
        conn = sqlite3.connect(
            self.path,
            timeout=self.BUSY_TIMEOUT_MS / 1000.0,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            apply_sidecar_pragmas(
                conn,
                profile=self._profile,
                enable_wal=False,
                read_only=True,
                busy_timeout_ms=self.BUSY_TIMEOUT_MS,
                foreign_keys=False,
            )
        except BaseException:
            self._close_connection_quietly(conn)
            raise
        self._read_conn = conn
        self._read_finalizer = weakref.finalize(self, self._close_connection_quietly, conn)
        return conn

    def _file_stat_signature(self) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
        def _one(target: Path) -> tuple[int, int] | None:
            try:
                st = os.stat(target)
                return (st.st_mtime_ns, st.st_size)
            except OSError:
                return None

        return (_one(self.path), _one(Path(f"{self.path}-wal")))

    def _invalidate_settings_cache(self) -> None:
        with self._read_lock:
            self._write_epoch += 1
            self._settings_cache_key = None
            self._settings_cache_value = None

    @staticmethod
    def _clone_configuration_snapshot(snapshot: dict) -> dict:
        return {
            "revision": snapshot["revision"],
            "values": dict(snapshot["values"]),
            "explicit": snapshot["explicit"],
        }

    def close(self) -> None:
        """Close any persistent read-only SQLite connection and clear cached settings."""
        with self._read_lock:
            self._closed = True
            self._settings_cache_key = None
            self._settings_cache_value = None
            self._close_read_conn_unlocked()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    @contextmanager
    def db(self, *, enable_wal=False, read_only=False, set_incremental_vacuum=False):
        if read_only and self._persistent_reader and not self._closed:
            with self._read_lock:
                conn = self._get_read_conn_unlocked()
                try:
                    yield conn
                except sqlite3.Error:
                    self._close_read_conn_unlocked()
                    raise
                finally:
                    if self._read_conn is conn:
                        try:
                            if conn.in_transaction:
                                conn.rollback()
                        except sqlite3.Error:
                            self._close_read_conn_unlocked()
            return

        db = sqlite3.connect(self.path, timeout=self.BUSY_TIMEOUT_MS / 1000.0)
        db.row_factory = sqlite3.Row
        try:
            if set_incremental_vacuum and not read_only:
                try:
                    db.execute("PRAGMA auto_vacuum = INCREMENTAL")
                except sqlite3.Error:
                    pass
            apply_sidecar_pragmas(
                db,
                profile=self._profile,
                enable_wal=enable_wal,
                read_only=read_only,
                busy_timeout_ms=self.BUSY_TIMEOUT_MS,
                foreign_keys=False,
                db_path=self.path,
            )
            with db:
                yield db
        finally:
            db.close()
            if not read_only:
                self._invalidate_settings_cache()

    def settings(self):
        snapshot = self.configuration_snapshot()
        return {"revision": snapshot["revision"], **snapshot["values"]}

    def configuration_snapshot(self):
        """Return semantic settings and which values were explicitly configured."""
        if self._persistent_reader and not self._closed:
            with self._read_lock:
                conn = self._get_read_conn_unlocked()
                try:
                    data_version = conn.execute("PRAGMA data_version").fetchone()[0]
                    cache_key = ("dv", data_version, self._write_epoch)
                    if self._settings_cache_key == cache_key and self._settings_cache_value is not None:
                        return self._clone_configuration_snapshot(self._settings_cache_value)
                    row = conn.execute("SELECT revision, payload, explicit FROM settings WHERE id=1").fetchone()
                    if conn.in_transaction:
                        conn.rollback()
                except sqlite3.Error:
                    self._close_read_conn_unlocked()
                    raise
                configured = json.loads(row["payload"])
                snapshot = {
                    "revision": row["revision"],
                    "values": {**DEFAULTS, **configured},
                    "explicit": frozenset(json.loads(row["explicit"])),
                }
                self._settings_cache_key = cache_key
                self._settings_cache_value = snapshot
                return self._clone_configuration_snapshot(snapshot)

        stat_sig = self._file_stat_signature()
        with self._read_lock:
            cache_key = ("stat", stat_sig, self._write_epoch)
            if self._settings_cache_key == cache_key and self._settings_cache_value is not None:
                return self._clone_configuration_snapshot(self._settings_cache_value)
        with self.db(read_only=True) as db:
            row = db.execute("SELECT revision, payload, explicit FROM settings WHERE id=1").fetchone()
        configured = json.loads(row["payload"])
        snapshot = {
            "revision": row["revision"],
            "values": {**DEFAULTS, **configured},
            "explicit": frozenset(json.loads(row["explicit"])),
        }
        post_sig = self._file_stat_signature()
        with self._read_lock:
            self._settings_cache_key = ("stat", post_sig, self._write_epoch)
            self._settings_cache_value = snapshot
        return self._clone_configuration_snapshot(snapshot)

    @staticmethod
    def validate_changes(changes):
        """Validate and normalize a semantic-settings patch without writing it."""
        if type(changes) is not dict or set(changes) - set(DEFAULTS):
            raise ValueError("unknown semantic settings")
        normalized = dict(changes)
        for name in PROBABILITY_FIELDS:
            probability = normalized.get(name)
            if type(probability) in (int, float):
                normalized[name] = float(probability)
        for name, value in normalized.items():
            if type(value) is not type(DEFAULTS[name]):
                raise ValueError("wrong semantic setting type")
            if type(value) is str and (len(value) > 200 or value != value.strip()):
                raise ValueError("invalid provider identifier")
            if name in INTEGER_LIMITS:
                low, high = INTEGER_LIMITS[name]
                if type(value) is not int or not low <= value <= high:
                    raise ValueError("semantic setting outside supported range")
            if name in PROBABILITY_FIELDS and not math.isfinite(value):
                raise ValueError("semantic setting outside supported range")
            if name in SETTING_OPTIONS and value not in SETTING_OPTIONS[name]:
                raise ValueError("unsupported semantic setting")
        return normalized

    def configure(self, changes, revision):
        changes = self.validate_changes(changes)
        snapshot = self.configuration_snapshot()
        settings = {"revision": snapshot["revision"], **snapshot["values"], **changes}
        if not (all(low <= settings[name] <= high for name, (low, high) in INTEGER_LIMITS.items())
                and all(math.isfinite(settings[name]) and 0 <= settings[name] <= 1
                        for name in PROBABILITY_FIELDS)):
            raise ValueError("semantic settings outside supported range")
        settings.pop("revision")
        explicit = sorted(set(snapshot["explicit"]) | set(changes))
        with self.db() as db:
            if not db.execute("UPDATE settings SET revision=revision+1,payload=?,explicit=? WHERE id=1 AND revision=?",
                              (encode(settings), encode(explicit), revision)).rowcount:
                raise TaskError("semantic_conflict", "settings changed; refresh before saving")
        return self.settings()

    def get(self, owner, kind, identifier, *, include_content: bool = True):
        cols = "*" if include_content else self._METADATA_COLUMNS
        with self.db(read_only=True) as db:
            row = db.execute(f"SELECT {cols} FROM items WHERE owner=? AND kind=? AND id=?", (owner, kind, identifier)).fetchone()
            if row is None:
                raise TaskError("semantic_item_missing", "catalog item is unavailable")
            return self._decode_item_row(row, include_content=include_content)

    def list(self, owner, kind, *, after="", limit=64, include_content: bool = True):
        cols = "*" if include_content else self._METADATA_COLUMNS
        with self.db(read_only=True) as db:
            rows = db.execute(f"SELECT {cols} FROM items WHERE owner=? AND kind=? AND id>? ORDER BY id LIMIT ?",
                              (owner, kind, after, limit)).fetchall()
            return [self._decode_item_row(r, include_content=include_content) for r in rows]

    def list_recent_page(self, owner, kind, *, after="", limit=24, collection_filter="all"):
        """Return up to ``limit`` items newest-first plus the next opaque cursor."""
        if type(after) is not str or type(limit) is not int or limit < 1:
            raise ValueError("invalid catalog pagination")
        if type(collection_filter) is not str or collection_filter not in COLLECTION_FILTERS:
            raise ValueError("invalid collection filter")
        if kind != "reaction" and collection_filter != "all":
            raise ValueError("collection filter requires reaction catalog")
        filter_sql = {
            "all": "",
            "awaiting_confirmation": " AND json_extract(payload, '$.collection_state')='awaiting_confirmation' AND enabled=0",
            "enabled": " AND enabled=1",
            "disabled": " AND enabled=0 AND COALESCE(json_extract(payload, '$.collection_state'), '')!='awaiting_confirmation'",
            "pending_analysis": " AND json_extract(payload, '$.analysis')='pending'",
        }[collection_filter]
        with self.db(read_only=True) as db:
            if after:
                if not after.startswith("r:") or not after[2:].isascii() or not after[2:].isdigit():
                    raise ValueError("invalid catalog cursor")
                cursor = int(after[2:])
                if cursor < 1:
                    raise ValueError("invalid catalog cursor")
                rows = db.execute(
                    "SELECT rowid AS _rowid, * FROM items WHERE owner=? AND kind=? AND rowid<?"
                    + filter_sql
                    + " ORDER BY rowid DESC LIMIT ?",
                    (owner, kind, cursor, limit + 1),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT rowid AS _rowid, * FROM items WHERE owner=? AND kind=?"
                    + filter_sql
                    + " ORDER BY rowid DESC LIMIT ?",
                    (owner, kind, limit + 1),
                ).fetchall()
        has_more = len(rows) > limit
        page = rows[:limit]
        next_after = f"r:{page[-1]['_rowid']}" if has_more else None
        items = [self._decode_item_row(row) for row in page]
        return items, next_after

    def list_awaiting_confirmation_reactions(self, owner, *, limit=500):
        """Return reaction items currently awaiting manual confirmation, newest-first."""
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError("invalid batch limit")
        with self.db(read_only=True) as db:
            rows = db.execute(
                "SELECT * FROM items WHERE owner=? AND kind='reaction' "
                "AND json_extract(payload, '$.collection_state')='awaiting_confirmation' AND enabled=0 "
                "ORDER BY rowid DESC LIMIT ?",
                (owner, limit),
            ).fetchall()
        return [self._decode_item_row(row) for row in rows]

    def reaction_frames(self, owner, identifier) -> tuple[bytes, ...]:
        """Load animation frame bytes for one reaction, resolving file markers transparently."""
        with self.db(read_only=True) as db:
            rows = db.execute(
                "SELECT content FROM reaction_frames WHERE owner=? AND id=? ORDER BY position",
                (owner, identifier),
            ).fetchall()
        return tuple(self._load_reaction_bytes(row[0]) for row in rows)

    def record_slang_candidates(self, owner, event_key, terms, *, observed_at):
        """Accumulate bounded vocabulary counts once per authorized input source."""
        if (type(owner) is not str or not owner or type(event_key) is not str or not event_key
                or type(observed_at) not in (int, float) or not math.isfinite(observed_at)):
            raise ValueError("invalid group vocabulary observation")
        normalized = tuple(dict.fromkeys(term for term in terms
            if type(term) is str and term.strip() and len(term) <= 64))
        if len(normalized) > 8:
            raise ValueError("too many group vocabulary candidates")
        with self.db() as db:
            inserted = db.execute("INSERT OR IGNORE INTO slang_candidate_events VALUES (?,?,?)",
                                  (owner, event_key, float(observed_at))).rowcount
            if inserted:
                for term in normalized:
                    db.execute("""INSERT INTO slang_candidates VALUES (?,?,1,?)
                        ON CONFLICT(owner,term) DO UPDATE SET
                        occurrences=MIN(999, slang_candidates.occurrences+1),
                        last_seen=MAX(slang_candidates.last_seen, excluded.last_seen)""",
                        (owner, term, float(observed_at)))
                db.execute("""DELETE FROM slang_candidate_events WHERE owner=? AND event_key NOT IN
                    (SELECT event_key FROM slang_candidate_events WHERE owner=?
                     ORDER BY observed_at DESC, event_key DESC LIMIT 512)""", (owner, owner))
                db.execute("""DELETE FROM slang_candidates WHERE owner=? AND term NOT IN
                    (SELECT term FROM slang_candidates WHERE owner=?
                     ORDER BY occurrences DESC, last_seen DESC, term LIMIT 80)""", (owner, owner))
            rows = db.execute("SELECT term,occurrences FROM slang_candidates WHERE owner=?",
                              (owner,)).fetchall()
        return {row["term"]: row["occurrences"] for row in rows}

    def slang_candidate_counts(self, owner):
        with self.db(read_only=True) as db:
            rows = db.execute("SELECT term,occurrences FROM slang_candidates WHERE owner=?",
                              (owner,)).fetchall()
        return {row["term"]: row["occurrences"] for row in rows}

    def put(self, owner, kind, identifier, payload, *, expected=0, content=None, enabled=True, frames=None):
        stored_content = content
        if kind == "reaction" and isinstance(content, (bytes, bytearray, memoryview)) and len(content) > 0:
            mime_type = ""
            if isinstance(payload, dict):
                desc = payload.get("descriptor")
                if isinstance(desc, dict):
                    mime_type = str(desc.get("mime_type") or "")
            stored_content = self._store_reaction_bytes(bytes(content), mime_type=mime_type)
        stored_frames = None
        if frames is not None:
            stored_frames = [
                (position, self._store_reaction_bytes(bytes(image)) if isinstance(image, (bytes, bytearray, memoryview)) and len(image) > 0 else image)
                for position, image in frames
            ]
        with self.db() as db:
            old = db.execute("SELECT * FROM items WHERE owner=? AND kind=? AND id=?", (owner, kind, identifier)).fetchone()
            if (old["revision"] if old else 0) != expected:
                raise TaskError("semantic_conflict", "item changed; refresh before saving")
            db.execute("INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?)", (owner, kind, identifier,
                       expected + 1, encode(payload), stored_content if stored_content is not None else old["content"] if old else None, int(enabled)))
            if stored_frames is not None:
                db.execute("DELETE FROM reaction_frames WHERE owner=? AND id=?", (owner, identifier))
                db.executemany("INSERT INTO reaction_frames VALUES (?,?,?,?)",
                               ((owner, identifier, position, image) for position, image in stored_frames))
            if kind == "reaction":
                now_ts = time.time()
                db.execute(
                    """INSERT INTO reaction_lifecycle(owner, id, locked, archived_reason, archived_at, created_at, updated_at)
                       VALUES (?, ?, 0, '', NULL, ?, ?)
                       ON CONFLICT(owner, id) DO UPDATE SET updated_at = excluded.updated_at""",
                    (owner, identifier, now_ts, now_ts),
                )
            db.execute("DELETE FROM vectors WHERE owner=? AND kind=? AND id=?", (owner, kind, identifier))
        return self.get(owner, kind, identifier)

    def set_reaction_locked(self, owner: str, identifier: str, *, locked: bool, now: float | None = None) -> dict:
        """Mark or unmark a reaction sticker as explicitly favorite-locked (immune to soft-eviction)."""
        ts = float(now) if now is not None else time.time()
        with self.db() as db:
            exists = db.execute(
                "SELECT 1 FROM items WHERE owner=? AND kind='reaction' AND id=?",
                (owner, identifier),
            ).fetchone()
            if exists is None:
                raise TaskError("semantic_item_missing", "semantic item is unavailable")
            db.execute(
                """INSERT INTO reaction_lifecycle(owner, id, locked, archived_reason, archived_at, created_at, updated_at)
                   VALUES (?, ?, ?, '', NULL, ?, ?)
                   ON CONFLICT(owner, id) DO UPDATE SET locked = excluded.locked, updated_at = excluded.updated_at""",
                (owner, identifier, 1 if locked else 0, ts, ts),
            )
        return {"owner": owner, "id": identifier, "locked": bool(locked), "updated_at": ts}

    def is_reaction_locked(self, owner: str, identifier: str) -> bool:
        with self.db(read_only=True) as db:
            row = db.execute(
                "SELECT locked FROM reaction_lifecycle WHERE owner=? AND id=?",
                (owner, identifier),
            ).fetchone()
        return bool(row is not None and row["locked"])

    def list_locked_reaction_ids(self, owner: str) -> set[str]:
        with self.db(read_only=True) as db:
            rows = db.execute(
                "SELECT id FROM reaction_lifecycle WHERE owner=? AND locked=1",
                (owner,),
            ).fetchall()
        return {str(row["id"]) for row in rows}

    def list_active_reaction_usage_stats(self, owner: str) -> list[dict]:
        """Return active enabled reactions with lock, creation, usage, and affinity metrics."""
        with self.db(read_only=True) as db:
            rows = db.execute(
                """SELECT i.id,
                          COALESCE(l.locked, 0) AS locked,
                          COALESCE(l.created_at, 0.0) AS created_at,
                          COALESCE((SELECT COUNT(*) FROM uses u WHERE u.owner = i.owner AND u.id = i.id), 0) AS use_count,
                          COALESCE((SELECT MAX(u.used_at) FROM uses u WHERE u.owner = i.owner AND u.id = i.id), 0.0) AS last_used_at,
                          COALESCE((SELECT SUM(a.score) FROM reaction_affinity a WHERE a.owner = i.owner AND a.id = i.id), 0) AS affinity_score
                   FROM items i
                   LEFT JOIN reaction_lifecycle l ON l.owner = i.owner AND l.id = i.id
                   WHERE i.owner = ? AND i.kind = 'reaction' AND i.enabled = 1""",
                (owner,),
            ).fetchall()
        return [
            {
                "id": str(row["id"]),
                "locked": bool(row["locked"]),
                "created_at": float(row["created_at"] or 0.0),
                "use_count": int(row["use_count"] or 0),
                "last_used_at": float(row["last_used_at"] or 0.0),
                "affinity_score": int(row["affinity_score"] or 0),
            }
            for row in rows
        ]

    def soft_archive_reactions_atomic(
        self,
        owner: str,
        identifiers,
        *,
        reason: str = "auto_soft_evict",
        now: float | None = None,
    ) -> list[str]:
        """Atomically soft-archive unlocked enabled reactions inside one SQLite transaction."""
        ids = [str(item_id).strip() for item_id in (identifiers or ()) if str(item_id).strip()]
        if not ids:
            return []
        ts = float(now) if now is not None else time.time()
        archived: list[str] = []
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for item_id in ids:
                lock_row = db.execute(
                    "SELECT locked FROM reaction_lifecycle WHERE owner=? AND id=?",
                    (owner, item_id),
                ).fetchone()
                if lock_row is not None and lock_row["locked"]:
                    continue
                updated = db.execute(
                    "UPDATE items SET enabled=0, revision=revision+1 WHERE owner=? AND kind='reaction' AND id=? AND enabled=1",
                    (owner, item_id),
                ).rowcount
                if updated:
                    db.execute(
                        """INSERT INTO reaction_lifecycle(owner, id, locked, archived_reason, archived_at, created_at, updated_at)
                           VALUES (?, ?, 0, ?, ?, ?, ?)
                           ON CONFLICT(owner, id) DO UPDATE SET
                               archived_reason = excluded.archived_reason,
                               archived_at = excluded.archived_at,
                               updated_at = excluded.updated_at""",
                        (owner, item_id, str(reason or "auto_soft_evict")[:64], ts, ts, ts),
                    )
                    archived.append(item_id)
        return archived

    def soft_archive_reaction(
        self,
        owner: str,
        identifier: str,
        *,
        reason: str = "auto_soft_evict",
        now: float | None = None,
    ) -> bool:
        return bool(self.soft_archive_reactions_atomic(owner, (identifier,), reason=reason, now=now))

    def restore_archived_reaction(self, owner: str, identifier: str, *, now: float | None = None) -> dict:
        """Restore a soft-archived reaction sticker back to enabled state."""
        ts = float(now) if now is not None else time.time()
        with self.db() as db:
            updated = db.execute(
                "UPDATE items SET enabled=1, revision=revision+1 WHERE owner=? AND kind='reaction' AND id=?",
                (owner, identifier),
            ).rowcount
            if not updated:
                raise TaskError("semantic_item_missing", "semantic item is unavailable")
            db.execute(
                """INSERT INTO reaction_lifecycle(owner, id, locked, archived_reason, archived_at, created_at, updated_at)
                   VALUES (?, ?, 0, '', NULL, ?, ?)
                   ON CONFLICT(owner, id) DO UPDATE SET
                       archived_reason = '',
                       archived_at = NULL,
                       updated_at = excluded.updated_at""",
                (owner, identifier, ts, ts),
            )
        return self.get(owner, "reaction", identifier)

    def list_archived_reactions(self, owner: str, *, limit: int = 200) -> list[dict]:
        """List soft-archived reaction stickers eligible for one-click restoration."""
        cap = max(1, min(500, int(limit)))
        with self.db(read_only=True) as db:
            rows = db.execute(
                """SELECT i.*, l.archived_reason, l.archived_at, COALESCE(l.locked, 0) AS locked
                   FROM items i
                   JOIN reaction_lifecycle l ON l.owner = i.owner AND l.id = i.id
                   WHERE i.owner = ? AND i.kind = 'reaction' AND i.enabled = 0 AND l.archived_reason != ''
                   ORDER BY COALESCE(l.archived_at, 0.0) DESC LIMIT ?""",
                (owner, cap),
            ).fetchall()
        out = []
        for row in rows:
            item = self._decode_item_row(row)
            item["archived_reason"] = str(row["archived_reason"] or "")
            item["archived_at"] = row["archived_at"]
            item["locked"] = bool(row["locked"])
            out.append(item)
        return out

    def migrate_reaction_blobs_to_files(self, *, batch_size: int = 64) -> dict[str, int]:
        """Losslessly offload legacy inline reaction & frame BLOBs to content-addressed files."""
        chunk = max(8, int(batch_size))
        items_migrated = 0
        frames_migrated = 0
        already_file_backed = 0
        bytes_offloaded = 0

        last_rowid = 0
        while True:
            with self.db(read_only=True) as db:
                rows = db.execute(
                    "SELECT rowid, owner, kind, id, payload, content FROM items "
                    "WHERE rowid > ? AND kind = 'reaction' AND content IS NOT NULL "
                    "ORDER BY rowid ASC LIMIT ?",
                    (last_rowid, chunk),
                ).fetchall()
            if not rows:
                break
            updates: list[tuple[bytes, str, str, str]] = []
            for row in rows:
                last_rowid = int(row["rowid"])
                raw = bytes(row["content"])
                if not raw or self.is_reaction_file_marker(raw):
                    already_file_backed += 1
                    continue
                mime_type = ""
                try:
                    desc = json.loads(row["payload"]).get("descriptor")
                    if isinstance(desc, dict):
                        mime_type = str(desc.get("mime_type") or "")
                except (TypeError, ValueError, AttributeError):
                    pass
                marker = self._store_reaction_bytes(raw, mime_type=mime_type)
                updates.append((marker, row["owner"], row["kind"], row["id"]))
                items_migrated += 1
                bytes_offloaded += max(0, len(raw) - len(marker))
            if updates:
                with self.db() as db:
                    db.executemany(
                        "UPDATE items SET content = ? WHERE owner = ? AND kind = ? AND id = ?",
                        updates,
                    )

        last_rowid = 0
        while True:
            with self.db(read_only=True) as db:
                rows = db.execute(
                    "SELECT rowid, owner, id, position, content FROM reaction_frames "
                    "WHERE rowid > ? ORDER BY rowid ASC LIMIT ?",
                    (last_rowid, chunk),
                ).fetchall()
            if not rows:
                break
            frame_updates: list[tuple[bytes, str, str, int]] = []
            for row in rows:
                last_rowid = int(row["rowid"])
                raw = bytes(row["content"])
                if not raw or self.is_reaction_file_marker(raw):
                    already_file_backed += 1
                    continue
                marker = self._store_reaction_bytes(raw)
                frame_updates.append((marker, row["owner"], row["id"], row["position"]))
                frames_migrated += 1
                bytes_offloaded += max(0, len(raw) - len(marker))
            if frame_updates:
                with self.db() as db:
                    db.executemany(
                        "UPDATE reaction_frames SET content = ? WHERE owner = ? AND id = ? AND position = ?",
                        frame_updates,
                    )

        return {
            "items_migrated": items_migrated,
            "frames_migrated": frames_migrated,
            "already_file_backed": already_file_backed,
            "bytes_offloaded": bytes_offloaded,
        }

    def gc_unreferenced_reaction_files(self, *, min_age_seconds: float = 300.0) -> dict[str, int]:
        """Remove unreferenced files under ``media/reactions`` older than *min_age_seconds*.

        The cutoff timestamp is captured *before* reading committed SQLite
        references so concurrent writers that flush a new file to disk before
        committing their metadata row are protected by the grace window.
        """
        if not self.reaction_media_root.exists():
            return {"removed_files": 0, "reclaimed_bytes": 0}
        grace = max(0.0, float(min_age_seconds))
        cutoff = time.time() - grace
        referenced: set[str] = set()
        with self.db(read_only=True) as db:
            for query in (
                "SELECT content FROM items WHERE content IS NOT NULL",
                "SELECT content FROM reaction_frames WHERE content IS NOT NULL",
            ):
                for row in db.execute(query):
                    raw = bytes(row[0])
                    if self.is_reaction_file_marker(raw):
                        try:
                            rel = raw[len(REACTION_FILE_MARKER):].decode("ascii", errors="strict")
                        except UnicodeDecodeError:
                            continue
                        if _REACTION_MARKER_RE.match(rel):
                            referenced.add(rel)
        removed = 0
        reclaimed = 0
        for file_path in self.reaction_media_root.rglob("*"):
            if not file_path.is_file() or file_path.name.startswith("."):
                continue
            rel = file_path.relative_to(self.reaction_media_root).as_posix()
            if rel not in referenced:
                try:
                    st = file_path.stat()
                    if grace > 0.0 and st.st_mtime >= cutoff:
                        continue
                    file_path.unlink()
                    removed += 1
                    reclaimed += st.st_size
                except OSError:
                    continue
        return {"removed_files": removed, "reclaimed_bytes": reclaimed}

    def delete(self, owner, kind, identifier, *, expected):
        with self.db() as db:
            row = db.execute("SELECT revision FROM items WHERE owner=? AND kind=? AND id=?",
                             (owner, kind, identifier)).fetchone()
            if row is None:
                raise TaskError("semantic_item_missing", "catalog item is unavailable")
            if row["revision"] != expected:
                raise TaskError("semantic_conflict", "item changed; refresh before deleting")
            db.execute("DELETE FROM vectors WHERE owner=? AND kind=? AND id=?", (owner, kind, identifier))
            if kind == "reaction":
                db.execute("DELETE FROM reaction_frames WHERE owner=? AND id=?", (owner, identifier))
                db.execute("DELETE FROM reaction_fingerprints WHERE owner_key=? AND item_id=?", (owner, identifier))
                db.execute(
                    "DELETE FROM reaction_dedup_ignored_pairs WHERE owner_key=? AND (left_id=? OR right_id=?)",
                    (owner, identifier, identifier),
                )
                db.execute("DELETE FROM uses WHERE owner=? AND id=?", (owner, identifier))
                db.execute("DELETE FROM reaction_deliveries WHERE owner=? AND id=?", (owner, identifier))
                db.execute("DELETE FROM reaction_affinity WHERE owner=? AND id=?", (owner, identifier))
                db.execute("DELETE FROM reaction_lifecycle WHERE owner=? AND id=?", (owner, identifier))
            db.execute("DELETE FROM items WHERE owner=? AND kind=? AND id=? AND revision=?",
                       (owner, kind, identifier, expected))
        return {"deleted": True}

    def record_reaction_collection(self, owner, run_key, scope, status, *, at, code=None, item_id=None, detail=None):
        terminal = {"added", "pending_confirmation", "duplicate", "rejected", "failed", "cancelled"}
        if (scope not in ("private_capture", "group_capture") or status not in terminal | {"checking"}
                or type(at) not in (int, float)):
            raise ValueError("invalid reaction collection record")
        safe_detail = sanitize_collection_detail(detail)
        with self.db() as db:
            previous = db.execute("SELECT status FROM reaction_collection_runs WHERE owner=? AND run_key=?",
                                  (owner, run_key)).fetchone()
            was_terminal = previous is not None and previous["status"] in terminal
            db.execute("""INSERT INTO reaction_collection_runs(owner,run_key,scope,status,code,item_id,updated_at,detail)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(owner,run_key) DO UPDATE SET scope=excluded.scope,status=excluded.status,
                code=excluded.code,item_id=excluded.item_id,updated_at=excluded.updated_at,detail=excluded.detail""",
                (owner, run_key, scope, status, code, item_id, float(at), safe_detail))
            if status in terminal and not was_terminal:
                db.execute("""INSERT INTO reaction_collection_totals VALUES (?,?,?,1)
                    ON CONFLICT(owner,scope,status) DO UPDATE SET count=count+1""",
                    (owner, scope, status))
            db.execute("""DELETE FROM reaction_collection_runs WHERE owner=? AND run_key NOT IN
                (SELECT run_key FROM reaction_collection_runs WHERE owner=? ORDER BY updated_at DESC LIMIT 100)""",
                (owner, owner))

    def reset_reaction_collection_failures(self, owner):
        """Clear persisted failure totals and failed run rows for one catalog owner."""
        with self.db() as db:
            cleared_totals = db.execute(
                "DELETE FROM reaction_collection_totals WHERE owner=? AND status='failed'",
                (owner,),
            ).rowcount
            cleared_runs = db.execute(
                "DELETE FROM reaction_collection_runs WHERE owner=? AND status='failed'",
                (owner,),
            ).rowcount
        return {"cleared_totals": cleared_totals, "cleared_runs": cleared_runs}

    def reaction_collection_summary(self, owner):
        scopes = ("private_capture", "group_capture")
        statuses = ("added", "pending_confirmation", "duplicate", "rejected", "failed", "cancelled")
        summary = {scope: {status: 0 for status in statuses} for scope in scopes}
        with self.db(read_only=True) as db:
            for row in db.execute("SELECT scope,status,count FROM reaction_collection_totals WHERE owner=?", (owner,)):
                if row["scope"] in summary and row["status"] in statuses:
                    summary[row["scope"]][row["status"]] = row["count"]
            recent = [dict(row) for row in db.execute("""SELECT scope,status,code,detail,updated_at
                FROM reaction_collection_runs WHERE owner=? ORDER BY updated_at DESC,run_key DESC LIMIT 8""",
                (owner,))]
        return {"totals": summary, "recent": recent}

    def promote_reaction_owner(self, source_owner, target_owner):
        """Copy a legacy window-owned reaction catalog to its stable role owner."""
        if source_owner == target_owner:
            return False
        with self.db() as db:
            if db.execute("SELECT 1 FROM reaction_owner_migrations WHERE source_owner=? AND target_owner=?",
                          (source_owner, target_owner)).fetchone():
                return False
            rows = db.execute("SELECT * FROM items WHERE owner=? AND kind='reaction' ORDER BY rowid, id",
                              (source_owner,)).fetchall()
            identifiers = tuple(row["id"] for row in rows)
            for row in rows:
                db.execute("INSERT OR IGNORE INTO items VALUES (?,?,?,?,?,?,?)",
                    (target_owner, row["kind"], row["id"], row["revision"], row["payload"],
                     row["content"], row["enabled"]))
                db.execute("INSERT OR IGNORE INTO vectors SELECT ?,kind,id,revision,model,hash,vector "
                           "FROM vectors WHERE owner=? AND kind='reaction' AND id=?",
                           (target_owner, source_owner, row["id"]))
                db.execute("INSERT OR IGNORE INTO reaction_frames SELECT ?,id,position,content "
                           "FROM reaction_frames WHERE owner=? AND id=?",
                           (target_owner, source_owner, row["id"]))
                db.execute("""INSERT OR IGNORE INTO reaction_fingerprints
                    (owner_key,item_id,sha256,phash,dhash,thumb64_rgb,aspect_ratio,is_animated,keyframe_hashes_json,updated_at)
                    SELECT ?,item_id,sha256,phash,dhash,thumb64_rgb,aspect_ratio,is_animated,keyframe_hashes_json,updated_at
                    FROM reaction_fingerprints WHERE owner_key=? AND item_id=?""",
                    (target_owner, source_owner, row["id"]))
                db.execute("INSERT OR IGNORE INTO uses SELECT ?,id,batch,used_at FROM uses "
                           "WHERE owner=? AND id=?", (target_owner, source_owner, row["id"]))
            db.execute("""INSERT OR IGNORE INTO reaction_dedup_tombstones
                (owner_key,fingerprint_key,sha256,phash,dhash,thumb64_rgb,aspect_ratio,is_animated,keyframe_hashes_json,reason,expires_at,created_at)
                SELECT ?,fingerprint_key,sha256,phash,dhash,thumb64_rgb,aspect_ratio,is_animated,keyframe_hashes_json,reason,expires_at,created_at
                FROM reaction_dedup_tombstones WHERE owner_key=?""", (target_owner, source_owner))
            db.execute("""INSERT OR IGNORE INTO reaction_dedup_ignored_pairs
                (owner_key,left_id,right_id,created_at)
                SELECT ?,left_id,right_id,created_at
                FROM reaction_dedup_ignored_pairs WHERE owner_key=?""", (target_owner, source_owner))
            for row in db.execute("SELECT batch,call,payload FROM offers WHERE owner=?", (source_owner,)).fetchall():
                try:
                    payload = json.loads(row["payload"])
                except (TypeError, ValueError):
                    continue
                if isinstance(payload, dict) and payload.get("kind") == "reaction":
                    db.execute("UPDATE offers SET owner=? WHERE batch=? AND call=? AND owner=?",
                               (target_owner, row["batch"], row["call"], source_owner))
            db.execute("""INSERT OR IGNORE INTO reaction_collection_runs
                (owner,run_key,scope,status,code,item_id,updated_at,detail)
                SELECT ?,run_key,scope,status,code,item_id,updated_at,detail FROM reaction_collection_runs
                WHERE owner=?""", (target_owner, source_owner))
            totals = db.execute("SELECT scope,status,count FROM reaction_collection_totals WHERE owner=?",
                                (source_owner,)).fetchall()
            for row in totals:
                db.execute("""INSERT INTO reaction_collection_totals VALUES (?,?,?,?)
                    ON CONFLICT(owner,scope,status) DO UPDATE SET count=count+excluded.count""",
                    (target_owner, row["scope"], row["status"], row["count"]))
            db.execute("INSERT INTO reaction_owner_migrations VALUES (?,?)", (source_owner, target_owner))
        return bool(identifiers)

    def unclaimed_legacy_reaction_owners(self, target_owner):
        """Return unclaimed catalogs made entirely from explicit V1 imports."""
        with self.db(read_only=True) as db:
            rows = db.execute("""SELECT i.owner FROM items i
                WHERE i.kind='reaction' AND i.owner<>?
                GROUP BY i.owner
                HAVING SUM(CASE WHEN json_extract(i.payload,'$.collection_source')='legacy_migration'
                                THEN 1 ELSE 0 END)=COUNT(*)
                AND NOT EXISTS (SELECT 1 FROM reaction_owner_migrations m
                                WHERE m.source_owner=i.owner)
                ORDER BY i.owner""", (target_owner,)).fetchall()
        return tuple(row["owner"] for row in rows)

    def vector(self, item, model):
        with self.db(read_only=True) as db:
            row = db.execute("SELECT * FROM vectors WHERE owner=? AND kind=? AND id=? AND model=?",
                             (item["owner"], item["kind"], item["id"], model)).fetchone()
            if row and row["revision"] == item["revision"] and row["hash"] == digest(item["payload"]):
                return decode_vector_tuple(row["vector"])
            return None

    def vectors_for_items(self, owner, kind, model, items):
        """Batch-fetch fresh raw vector payloads (float16 BLOB or legacy JSON) for *items*."""
        if not items or not model:
            return {}
        expected = {
            item["id"]: (item["revision"], digest(item["payload"]))
            for item in items
        }
        identifiers = tuple(expected)
        matched = {}
        chunk_size = 500
        with self.db(read_only=True) as db:
            for start in range(0, len(identifiers), chunk_size):
                chunk = identifiers[start:start + chunk_size]
                marks = ",".join("?" for _ in chunk)
                rows = db.execute(
                    f"SELECT id, revision, hash, vector FROM vectors "
                    f"WHERE owner=? AND kind=? AND model=? AND id IN ({marks})",
                    (owner, kind, model, *chunk),
                ).fetchall()
                for row in rows:
                    item_id = row["id"]
                    rev_hash = expected.get(item_id)
                    if rev_hash is not None and row["revision"] == rev_hash[0] and row["hash"] == rev_hash[1]:
                        matched[item_id] = row["vector"]
        return matched

    def put_vector(self, item, model, vector):
        current = self.get(item["owner"], item["kind"], item["id"], include_content=False)
        if current["revision"] != item["revision"] or current["payload"] != item["payload"] or not current["enabled"]:
            return False
        encoded_blob = encode_vector_blob(vector)
        with self.db() as db:
            db.execute("INSERT OR REPLACE INTO vectors VALUES (?,?,?,?,?,?,?)", (item["owner"], item["kind"],
                       item["id"], item["revision"], model, digest(item["payload"]), encoded_blob))
        return True

    def offer(self, batch, call, owner, payload):
        with self.db() as db:
            old = db.execute("SELECT owner,payload FROM offers WHERE batch=? AND call=?", (batch, call)).fetchone()
            if old and tuple(old) != (owner, encode(payload)):
                raise TaskError("semantic_offer_conflict", "original semantic result cannot be replaced")
            db.execute("INSERT OR IGNORE INTO offers VALUES (?,?,?,?)", (batch, call, owner, encode(payload)))

    def offers(self, batch, owner):
        with self.db(read_only=True) as db:
            return [(r["call"], json.loads(r["payload"])) for r in db.execute(
                "SELECT * FROM offers WHERE batch=? AND owner=? ORDER BY call", (batch, owner))]

    def upsert_reaction_fingerprint(self, owner, item_id, fingerprint, *, updated_at=None):
        """Persist or refresh one reaction's perceptual fingerprint."""
        ts = float(time.time() if updated_at is None else updated_at)
        with self.db() as db:
            db.execute(
                """INSERT INTO reaction_fingerprints
                   (owner_key, item_id, sha256, phash, dhash, thumb64_rgb,
                    aspect_ratio, is_animated, keyframe_hashes_json, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(owner_key, item_id) DO UPDATE SET
                     sha256=excluded.sha256,
                     phash=excluded.phash,
                     dhash=excluded.dhash,
                     thumb64_rgb=excluded.thumb64_rgb,
                     aspect_ratio=excluded.aspect_ratio,
                     is_animated=excluded.is_animated,
                     keyframe_hashes_json=excluded.keyframe_hashes_json,
                     updated_at=excluded.updated_at""",
                (
                    owner,
                    item_id,
                    fingerprint.sha256,
                    fingerprint.phash_hex,
                    fingerprint.dhash_hex,
                    bytes(fingerprint.thumb64_rgb),
                    float(fingerprint.aspect_ratio),
                    int(bool(fingerprint.is_animated)),
                    fingerprint.keyframe_hashes_json,
                    ts,
                ),
            )

    def get_reaction_fingerprint(self, owner, item_id):
        from companion_v2.expression.reaction_dedup import ReactionFingerprint
        with self.db(read_only=True) as db:
            row = db.execute(
                "SELECT * FROM reaction_fingerprints WHERE owner_key=? AND item_id=?",
                (owner, item_id),
            ).fetchone()
        return ReactionFingerprint.from_row(row) if row is not None else None

    def list_reaction_fingerprint_entries(self, owner):
        """Return ``(item_id, title, ReactionFingerprint)`` tuples for all indexed reactions."""
        from companion_v2.expression.reaction_dedup import ReactionFingerprint
        with self.db(read_only=True) as db:
            rows = db.execute(
                """SELECT rf.*, COALESCE(json_extract(i.payload, '$.name'), '') AS item_title
                   FROM reaction_fingerprints rf
                   JOIN items i ON i.owner=rf.owner_key AND i.kind='reaction' AND i.id=rf.item_id
                   WHERE rf.owner_key=?""",
                (owner,),
            ).fetchall()
        return [
            (row["item_id"], str(row["item_title"] or ""), ReactionFingerprint.from_row(row))
            for row in rows
        ]

    def count_missing_reaction_fingerprints(self, owner) -> int:
        with self.db(read_only=True) as db:
            row = db.execute(
                """SELECT COUNT(*) FROM items i
                   LEFT JOIN reaction_fingerprints rf
                     ON rf.owner_key=i.owner AND rf.item_id=i.id
                   WHERE i.owner=? AND i.kind='reaction' AND i.content IS NOT NULL AND rf.item_id IS NULL""",
                (owner,),
            ).fetchone()
        return int(row[0]) if row else 0

    def backfill_reaction_fingerprints(self, owner, *, limit=None, now=None) -> dict[str, int]:
        """Lazily backfill perceptual fingerprints for existing catalog reactions."""
        from companion_v2.expression.reaction_dedup import compute_fingerprint_from_bytes
        ts = float(time.time() if now is None else now)
        query = """SELECT i.id, i.payload, i.content FROM items i
                   LEFT JOIN reaction_fingerprints rf
                     ON rf.owner_key=i.owner AND rf.item_id=i.id
                   WHERE i.owner=? AND i.kind='reaction' AND i.content IS NOT NULL AND rf.item_id IS NULL
                   ORDER BY i.rowid ASC"""
        params: list = [owner]
        if limit is not None:
            query += " LIMIT ?"
            params.append(max(1, int(limit)))
        with self.db(read_only=True) as db:
            rows = db.execute(query, params).fetchall()
        if not rows:
            return {"backfilled": 0, "skipped": 0, "failed": 0}
        records = []
        failed = 0
        skipped = 0
        for row in rows:
            item_id = row["id"]
            try:
                content = self._load_reaction_bytes(row["content"])
            except Exception:
                failed += 1
                continue
            if not content:
                skipped += 1
                continue
            try:
                payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else {}
            except (TypeError, ValueError):
                payload = {}
            desc = payload.get("descriptor") if isinstance(payload, dict) and isinstance(payload.get("descriptor"), dict) else {}
            width = int(desc.get("width") or 0)
            height = int(desc.get("height") or 0)
            is_animated = None
            frame_contents = None
            if desc.get("frames"):
                try:
                    frame_contents = self.reaction_frames(owner, item_id)
                    if frame_contents:
                        frame_count = int(desc.get("frame_count") or len(frame_contents))
                        is_animated = frame_count > 1 or len(frame_contents) > 1
                except Exception:
                    frame_contents = None
            try:
                fp = compute_fingerprint_from_bytes(
                    content,
                    frame_contents=frame_contents,
                    sha256=str(desc.get("content_hash") or "") or hashlib.sha256(content).hexdigest(),
                    is_animated=is_animated,
                    width=width,
                    height=height,
                )
            except Exception:
                failed += 1
                continue
            records.append((
                owner,
                item_id,
                fp.sha256,
                fp.phash_hex,
                fp.dhash_hex,
                bytes(fp.thumb64_rgb),
                float(fp.aspect_ratio),
                int(bool(fp.is_animated)),
                fp.keyframe_hashes_json,
                ts,
            ))
        if records:
            with self.db() as db:
                db.executemany(
                    """INSERT INTO reaction_fingerprints
                       (owner_key, item_id, sha256, phash, dhash, thumb64_rgb,
                        aspect_ratio, is_animated, keyframe_hashes_json, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(owner_key, item_id) DO UPDATE SET
                         sha256=excluded.sha256,
                         phash=excluded.phash,
                         dhash=excluded.dhash,
                         thumb64_rgb=excluded.thumb64_rgb,
                         aspect_ratio=excluded.aspect_ratio,
                         is_animated=excluded.is_animated,
                         keyframe_hashes_json=excluded.keyframe_hashes_json,
                         updated_at=excluded.updated_at""",
                    records,
                )
        return {"backfilled": len(records), "skipped": skipped, "failed": failed}

    def put_reaction_tombstone(self, owner, fingerprint, *, reason, ttl_seconds=None, now=None):
        """Record a negative-cache tombstone for a rejected or deleted reaction."""
        from companion_v2.expression.reaction_dedup import TOMBSTONE_REASONS
        if reason not in TOMBSTONE_REASONS:
            raise ValueError("invalid tombstone reason")
        ts = float(time.time() if now is None else now)
        expires_at = None if ttl_seconds is None else ts + max(0.0, float(ttl_seconds))
        with self.db() as db:
            db.execute(
                """INSERT INTO reaction_dedup_tombstones
                   (owner_key, fingerprint_key, sha256, phash, dhash, thumb64_rgb,
                    aspect_ratio, is_animated, keyframe_hashes_json, reason, expires_at, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(owner_key, fingerprint_key) DO UPDATE SET
                     sha256=excluded.sha256,
                     phash=excluded.phash,
                     dhash=excluded.dhash,
                     thumb64_rgb=excluded.thumb64_rgb,
                     aspect_ratio=excluded.aspect_ratio,
                     is_animated=excluded.is_animated,
                     keyframe_hashes_json=excluded.keyframe_hashes_json,
                     reason=excluded.reason,
                     expires_at=excluded.expires_at,
                     created_at=excluded.created_at""",
                (
                    owner,
                    fingerprint.fingerprint_key,
                    fingerprint.sha256,
                    fingerprint.phash_hex,
                    fingerprint.dhash_hex,
                    bytes(fingerprint.thumb64_rgb),
                    float(fingerprint.aspect_ratio),
                    int(bool(fingerprint.is_animated)),
                    fingerprint.keyframe_hashes_json,
                    reason,
                    expires_at,
                    ts,
                ),
            )

    def list_reaction_tombstones(self, owner, *, now=None, include_expired=False):
        """Return active ``(fingerprint_key, reason, ReactionFingerprint)`` tuples."""
        from companion_v2.expression.reaction_dedup import ReactionFingerprint
        ts = float(time.time() if now is None else now)
        with self.db(read_only=True) as db:
            if include_expired:
                rows = db.execute(
                    "SELECT * FROM reaction_dedup_tombstones WHERE owner_key=?",
                    (owner,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM reaction_dedup_tombstones WHERE owner_key=? AND (expires_at IS NULL OR expires_at>?)",
                    (owner, ts),
                ).fetchall()
        return [
            (str(row["fingerprint_key"]), str(row["reason"]), ReactionFingerprint.from_row(row))
            for row in rows
        ]

    def count_reaction_tombstones(self, owner, *, now=None) -> dict:
        ts = float(time.time() if now is None else now)
        by_reason = {"manual_reject": 0, "manual_delete": 0, "vlm_rejected": 0}
        with self.db(read_only=True) as db:
            rows = db.execute(
                """SELECT reason, COUNT(*) AS cnt FROM reaction_dedup_tombstones
                   WHERE owner_key=? AND (expires_at IS NULL OR expires_at>?)
                   GROUP BY reason""",
                (owner, ts),
            ).fetchall()
        total = 0
        for row in rows:
            cnt = int(row["cnt"])
            total += cnt
            if row["reason"] in by_reason:
                by_reason[row["reason"]] = cnt
        return {"total": total, "by_reason": by_reason}

    def delete_matching_reaction_tombstones(self, owner, fingerprint, *, mode="perceptual", now=None) -> int:
        """Clear tombstones matching *fingerprint* (used when a user explicitly uploads an image)."""
        from companion_v2.expression.reaction_dedup import compare_fingerprints
        tombstones = self.list_reaction_tombstones(owner, now=now, include_expired=True)
        matched_keys: list[str] = []
        for fp_key, _reason, tomb_fp in tombstones:
            if fingerprint.sha256 and tomb_fp.sha256 == fingerprint.sha256:
                matched_keys.append(fp_key)
            elif mode == "perceptual":
                match = compare_fingerprints(fingerprint, tomb_fp, is_tombstone=True, allow_soft=False)
                if match is not None and match.is_hard:
                    matched_keys.append(fp_key)
        if not matched_keys:
            return 0
        with self.db() as db:
            marks = ",".join("?" for _ in matched_keys)
            return db.execute(
                f"DELETE FROM reaction_dedup_tombstones WHERE owner_key=? AND fingerprint_key IN ({marks})",
                (owner, *matched_keys),
            ).rowcount

    def clear_reaction_tombstones(self, owner, *, reason=None) -> int:
        from companion_v2.expression.reaction_dedup import TOMBSTONE_REASONS
        if reason is not None and reason not in TOMBSTONE_REASONS:
            raise ValueError("invalid tombstone reason")
        with self.db() as db:
            if reason is None:
                return db.execute("DELETE FROM reaction_dedup_tombstones WHERE owner_key=?", (owner,)).rowcount
            return db.execute(
                "DELETE FROM reaction_dedup_tombstones WHERE owner_key=? AND reason=?",
                (owner, reason),
            ).rowcount

    def reaction_usage_and_affinity_stats(self, owner):
        """Return per-item usage counts and cumulative affinity scores for one owner."""
        usage_counts: dict[str, int] = {}
        affinity_scores: dict[str, int] = {}
        with self.db(read_only=True) as db:
            for row in db.execute("SELECT id, COUNT(*) AS cnt FROM uses WHERE owner=? GROUP BY id", (owner,)):
                usage_counts[str(row["id"])] = int(row["cnt"])
            for row in db.execute(
                "SELECT id, COALESCE(SUM(score), 0) AS total_score FROM reaction_affinity WHERE owner=? GROUP BY id",
                (owner,),
            ):
                affinity_scores[str(row["id"])] = int(row["total_score"])
        return usage_counts, affinity_scores

    def reaction_dedup_state_token(self, owner) -> str:
        """Compute a deterministic 64-char edit token guarding dedup cleanup mutations."""
        with self.db(read_only=True) as db:
            items = [
                (row["id"], int(row["revision"]), int(row["enabled"]))
                for row in db.execute(
                    "SELECT id, revision, enabled FROM items WHERE owner=? AND kind='reaction' ORDER BY id",
                    (owner,),
                ).fetchall()
            ]
            tomb_row = db.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(MAX(created_at), 0) AS latest FROM reaction_dedup_tombstones WHERE owner_key=?",
                (owner,),
            ).fetchone()
        return digest([
            "reaction-dedup-state.v1",
            owner,
            items,
            int(tomb_row["cnt"]) if tomb_row else 0,
            round(float(tomb_row["latest"]), 3) if tomb_row else 0.0,
        ])

    def list_reactions_with_fingerprints(self, owner):
        """Return all reaction items with their indexed fingerprints (after lazy backfill)."""
        from companion_v2.expression.reaction_dedup import ReactionFingerprint
        with self.db(read_only=True) as db:
            rows = db.execute(
                """SELECT i.id, i.revision, i.enabled, i.payload,
                          rf.sha256, rf.phash, rf.dhash, rf.thumb64_rgb,
                          rf.aspect_ratio, rf.is_animated, rf.keyframe_hashes_json
                   FROM items i
                   JOIN reaction_fingerprints rf
                     ON rf.owner_key=i.owner AND rf.item_id=i.id
                   WHERE i.owner=? AND i.kind='reaction'
                   ORDER BY i.rowid ASC""",
                (owner,),
            ).fetchall()
        results = []
        for row in rows:
            try:
                payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else {}
            except (TypeError, ValueError):
                payload = {}
            results.append({
                "id": str(row["id"]),
                "revision": int(row["revision"]),
                "enabled": bool(row["enabled"]),
                "payload": payload if isinstance(payload, dict) else {},
                "fingerprint": ReactionFingerprint.from_row(row),
            })
        return results

    def merge_reaction_duplicate(
        self,
        owner,
        keep_id,
        remove_id,
        *,
        expected_keep_revision=None,
        expected_remove_revision=None,
    ) -> dict:
        """Atomically merge *remove_id* into *keep_id*, preserving usage, affinity, and missing metadata."""
        if not keep_id or not remove_id or keep_id == remove_id:
            raise ValueError("keep_id and remove_id must be distinct non-empty IDs")
        metadata_fields = ("name", "description", "visible_text", "tags", "emotions", "intents")
        with self.db() as db:
            keep_row = db.execute(
                "SELECT * FROM items WHERE owner=? AND kind='reaction' AND id=?",
                (owner, keep_id),
            ).fetchone()
            remove_row = db.execute(
                "SELECT * FROM items WHERE owner=? AND kind='reaction' AND id=?",
                (owner, remove_id),
            ).fetchone()
            if keep_row is None or remove_row is None:
                raise TaskError("semantic_item_missing", "catalog item is unavailable")
            if expected_keep_revision is not None and keep_row["revision"] != expected_keep_revision:
                raise TaskError("semantic_conflict", "kept reaction changed; refresh before merging")
            if expected_remove_revision is not None and remove_row["revision"] != expected_remove_revision:
                raise TaskError("semantic_conflict", "duplicate reaction changed; refresh before merging")

            # Merge usage logs
            merged_uses = db.execute(
                """INSERT OR IGNORE INTO uses (owner, id, batch, used_at)
                   SELECT owner, ?, batch, used_at FROM uses WHERE owner=? AND id=?""",
                (keep_id, owner, remove_id),
            ).rowcount

            # Merge delivery history
            db.execute(
                """INSERT OR IGNORE INTO reaction_deliveries
                   (owner, actor, batch, id, delivered_at, feedback_event, feedback_signal)
                   SELECT owner, actor, batch, ?, delivered_at, feedback_event, feedback_signal
                   FROM reaction_deliveries WHERE owner=? AND id=?""",
                (keep_id, owner, remove_id),
            )

            # Merge per-actor affinity scores and feedback counters
            affinity_rows = db.execute(
                "SELECT actor, score, positive_count, negative_count FROM reaction_affinity WHERE owner=? AND id=?",
                (owner, remove_id),
            ).fetchall()
            merged_affinity = 0
            for aff in affinity_rows:
                db.execute(
                    """INSERT INTO reaction_affinity (owner, actor, id, score, positive_count, negative_count)
                       VALUES (?,?,?,?,?,?)
                       ON CONFLICT(owner, actor, id) DO UPDATE SET
                         score=reaction_affinity.score+excluded.score,
                         positive_count=reaction_affinity.positive_count+excluded.positive_count,
                         negative_count=reaction_affinity.negative_count+excluded.negative_count""",
                    (owner, aff["actor"], keep_id, int(aff["score"]), int(aff["positive_count"]), int(aff["negative_count"])),
                )
                merged_affinity += 1

            # Backfill any blank metadata fields on keep from remove
            keep_payload = json.loads(keep_row["payload"])
            remove_payload = json.loads(remove_row["payload"])
            payload_changed = False
            for field in metadata_fields:
                if not str(keep_payload.get(field) or "").strip() and str(remove_payload.get(field) or "").strip():
                    keep_payload[field] = remove_payload[field]
                    payload_changed = True
            existing_similar = keep_payload.get("similar_items")
            if isinstance(existing_similar, list):
                filtered_similar = [
                    entry for entry in existing_similar
                    if not (isinstance(entry, dict) and str(entry.get("id") or "") == remove_id)
                ]
                if len(filtered_similar) != len(existing_similar):
                    if filtered_similar:
                        keep_payload["similar_items"] = filtered_similar
                    else:
                        keep_payload.pop("similar_items", None)
                    payload_changed = True
            keep_revision = int(keep_row["revision"])
            if payload_changed:
                keep_payload["text"] = "；".join(str(keep_payload.get(k) or "") for k in metadata_fields)
                keep_revision += 1
                db.execute(
                    "UPDATE items SET revision=?, payload=? WHERE owner=? AND kind='reaction' AND id=?",
                    (keep_revision, encode(keep_payload), owner, keep_id),
                )
                db.execute("DELETE FROM vectors WHERE owner=? AND kind='reaction' AND id=?", (owner, keep_id))

            # Cleanly delete the duplicate item and its dependent rows
            db.execute("DELETE FROM vectors WHERE owner=? AND kind='reaction' AND id=?", (owner, remove_id))
            db.execute("DELETE FROM reaction_frames WHERE owner=? AND id=?", (owner, remove_id))
            db.execute("DELETE FROM reaction_fingerprints WHERE owner_key=? AND item_id=?", (owner, remove_id))
            db.execute(
                "DELETE FROM reaction_dedup_ignored_pairs WHERE owner_key=? AND (left_id=? OR right_id=?)",
                (owner, remove_id, remove_id),
            )
            db.execute("DELETE FROM uses WHERE owner=? AND id=?", (owner, remove_id))
            db.execute("DELETE FROM reaction_deliveries WHERE owner=? AND id=?", (owner, remove_id))
            db.execute("DELETE FROM reaction_affinity WHERE owner=? AND id=?", (owner, remove_id))
            db.execute("DELETE FROM items WHERE owner=? AND kind='reaction' AND id=?", (owner, remove_id))

        return {
            "keep_id": keep_id,
            "keep_revision": keep_revision,
            "remove_id": remove_id,
            "merged_uses": merged_uses,
            "merged_affinity": merged_affinity,
            "metadata_enriched": payload_changed,
        }

    def add_ignored_reaction_pair(self, owner, left_id, right_id, *, now=None) -> tuple[str, str]:
        """Mark two reactions as distinct so future dedup scans suppress soft-match suggestions."""
        if (type(left_id) is not str or type(right_id) is not str
                or not left_id or not right_id or left_id == right_id):
            raise ValueError("left_id and right_id must be distinct non-empty IDs")
        a, b = (left_id, right_id) if left_id < right_id else (right_id, left_id)
        ts = float(time.time() if now is None else now)
        with self.db() as db:
            db.execute(
                """INSERT INTO reaction_dedup_ignored_pairs (owner_key, left_id, right_id, created_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(owner_key, left_id, right_id) DO UPDATE SET
                     created_at=excluded.created_at""",
                (owner, a, b, ts),
            )
        return a, b

    def list_ignored_reaction_pairs(self, owner) -> frozenset[tuple[str, str]]:
        """Return canonical ``(left_id, right_id)`` pairs explicitly marked distinct."""
        with self.db(read_only=True) as db:
            rows = db.execute(
                "SELECT left_id, right_id FROM reaction_dedup_ignored_pairs WHERE owner_key=?",
                (owner,),
            ).fetchall()
        return frozenset((str(row["left_id"]), str(row["right_id"])) for row in rows)

    def remove_ignored_reaction_pair(self, owner, left_id, right_id) -> int:
        if type(left_id) is not str or type(right_id) is not str or not left_id or not right_id:
            return 0
        a, b = (left_id, right_id) if left_id < right_id else (right_id, left_id)
        with self.db() as db:
            return db.execute(
                "DELETE FROM reaction_dedup_ignored_pairs WHERE owner_key=? AND left_id=? AND right_id=?",
                (owner, a, b),
            ).rowcount
