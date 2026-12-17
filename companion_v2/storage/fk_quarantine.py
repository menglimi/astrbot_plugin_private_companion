"""Durable recovery records for schema migrations with pre-existing FK gaps."""

from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile


def _scope(db: sqlite3.Connection) -> dict[str, str]:
    values = dict(db.execute(
        "SELECT key, value FROM runtime_metadata WHERE key IN ('schema_version', 'installation_id')"
    ))
    if len(values) != 2 or not all(values.values()):
        raise ValueError("missing source identity")
    return values


def _encode(value: object) -> object:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"__bytes_hex__": bytes(value).hex()}
    raise TypeError("unsupported SQLite value")


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def verified_rows(path: Path, db: sqlite3.Connection, *, expected: dict | None = None):
    """Yield one batch. Consume to EOF before committing any changes."""
    scope = _scope(db)
    digest = sha256(json.dumps(scope, sort_keys=True).encode())
    count = 0
    with path.open("rb") as stream:
        for line in stream:
            item = json.loads(line)
            if "row" not in item:
                if (count and (expected is None or item == expected)
                        and item == {**scope, "count": count, "sha256": digest.hexdigest()}
                        and not stream.read(1)):
                    return
                break
            count += 1
            digest.update(line)
            yield item
    raise ValueError("unverified foreign key quarantine")


def save_batch(db: sqlite3.Connection, keys: dict[tuple[str, int], None]) -> None:
    """Persist one pass before deleting any row, while holding the migration transaction."""
    store = next((Path(row[2]) for row in db.execute("PRAGMA database_list")
                  if row[1] == "main" and row[2]), None)
    if not store or not db.in_transaction or db.execute("PRAGMA foreign_keys").fetchone()[0]:
        raise ValueError("expected an isolated migration transaction")
    scope = _scope(db)
    digest = sha256(json.dumps(scope, sort_keys=True).encode())
    with NamedTemporaryFile(dir=store.parent, prefix=store.name + ".fk-repair-",
                            suffix=".jsonl", delete=False) as stream:
        path = Path(stream.name)
        for table, rowid in keys:
            row = db.execute(f"SELECT * FROM {quote(table)} WHERE rowid = ?", (rowid,)).fetchone()
            if row is None:
                raise ValueError("unresolved foreign key row")
            data = {"table": table, "rowid": rowid, "row": dict(row)}
            line = (json.dumps(data, ensure_ascii=False, default=_encode, allow_nan=False) + "\n").encode()
            stream.write(line)
            digest.update(line)
        footer = {**scope, "count": len(keys), "sha256": digest.hexdigest()}
        stream.write((json.dumps(footer) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())

    for _ in verified_rows(path, db, expected=footer):
        pass
