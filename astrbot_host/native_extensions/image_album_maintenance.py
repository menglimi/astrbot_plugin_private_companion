"""Maintenance of exact, receipt-bound native artifacts without loading the image library."""

from __future__ import annotations

from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3

from companion_v2.storage.album_files import file_proof, remove_verified

from .image_native.store import NATIVE_IMAGE_FILE_MARKER, _MARKER_REL_RE
from .image_native.types import fingerprint


class NativeAlbumMaintenance:
    """Use an existing store only. Opening a disconnected path must never create a new DB."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)
        self.root = self.directory / "media" / "images"
        self.path = self.directory / "native_image.sqlite3"

    @contextmanager
    def _open(self, *, write=False):
        if not self.path.is_file() or self.path.resolve() != self.path.absolute():
            raise ValueError("native album unavailable")
        uri = self.path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=2.0)) as db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    @staticmethod
    def _verify(row, target):
        metadata = json.loads(row["metadata"])
        receipt = metadata.pop("operation_receipt")
        if (row["state"] != "succeeded" or json.loads(row["receipt"]) != receipt
                or metadata not in receipt["artifacts"]
                or fingerprint({k: v for k, v in receipt.items() if k != "fingerprint"}) != receipt["fingerprint"]
                or row["scope"] != metadata["scope_key"] or row["ordinal"] != target["ordinal"]
                or row["operation_id"] != target["operation_id"]
                or any(metadata[key] != target[key] for key in (
                    "artifact_id", "operation_id", "origin_key", "invocation_id", "ordinal", "size_bytes"))
                or metadata["sha256"] != target["content_hash"]
                or metadata["media_type"] != target["mime_type"]):
            raise ValueError("native artifact receipt changed")
        data = bytes(row["data"])
        if not data.startswith(NATIVE_IMAGE_FILE_MARKER):
            if len(data) != target["size_bytes"] or hashlib.sha256(data).hexdigest() != target["content_hash"]:
                raise ValueError("native artifact changed")
            return None
        rel = data[len(NATIVE_IMAGE_FILE_MARKER):].decode("ascii")
        if (not _MARKER_REL_RE.fullmatch(rel) or rel[:2] != rel[3:5] or rel[3:67] != target["content_hash"]):
            raise ValueError("native artifact path changed")
        return rel

    @staticmethod
    def _row(db, target):
        return db.execute("""
            SELECT a.metadata, a.scope, a.operation_id, a.ordinal, a.data, o.receipt, o.state
            FROM artifacts a JOIN operations o ON o.id=a.operation_id AND o.scope=a.scope
            WHERE a.id=?
        """, (target["artifact_id"],)).fetchone()

    @staticmethod
    def _references(db, rel):
        marker = NATIVE_IMAGE_FILE_MARKER + rel.encode("ascii")
        return {row[0] for row in db.execute("SELECT id FROM artifacts WHERE length(data)=? AND data=?",
                                            (len(marker), marker))}

    def preview(self, targets):
        ids = {item["artifact_id"] for item in targets}
        files = {}
        with self._open() as db:
            db.execute("BEGIN")
            for target in targets:
                row = self._row(db, target)
                if row is None:
                    raise ValueError("native artifact unavailable")
                name = self._verify(row, target)
                if name and name not in files and not self._references(db, name) - ids:
                    proof = file_proof(self.root, name, target["content_hash"], size=target["size_bytes"])
                    if not proof:
                        raise ValueError("native album file changed")
                    files[name] = proof
        return {"targets": targets, "files": list(files.values())}

    def retire(self, targets):
        # The main DB already contains the recovery plan. Missing rows on
        # replay are safe, and no other operation or same-content row is touched.
        with self._open(write=True) as db:
            for target in targets:
                row = self._row(db, target)
                if row is None:
                    if db.execute("SELECT 1 FROM artifacts WHERE id=?", (target["artifact_id"],)).fetchone():
                        raise ValueError("native operation unavailable")
                    continue
                self._verify(row, target)
                db.execute("DELETE FROM artifacts WHERE scope=? AND id=? AND operation_id=? AND ordinal=?",
                           (row["scope"], target["artifact_id"], target["operation_id"], target["ordinal"]))

    def references(self):
        """Inspect marker-sized values only. Inline artifacts may be many megabytes."""
        with self._open() as db:
            names = set()
            for row in db.execute("SELECT data FROM artifacts WHERE length(data)<=96"):
                raw = bytes(row[0])
                if not raw.startswith(NATIVE_IMAGE_FILE_MARKER):
                    continue
                rel = raw[len(NATIVE_IMAGE_FILE_MARKER):].decode("ascii")
                if not _MARKER_REL_RE.fullmatch(rel) or rel[:2] != rel[3:5]:
                    raise ValueError("invalid native image marker")
                names.add(rel)
            return names

    def remove_orphan(self, proof):
        # ImageStore rechecks offloaded files under the same SQLite writer lock
        # before publishing a marker. Pending jobs alone have no file ownership.
        with self._open(write=True) as db:
            if self._references(db, proof["name"]):
                return "still_referenced"
            return remove_verified(self.root, proof)
