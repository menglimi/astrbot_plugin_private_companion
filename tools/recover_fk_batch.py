"""Preview migration batches or restore to a NEW offline database copy.

Run as python -m tools.recover_fk_batch source.sqlite3 batch.jsonl [--output new.sqlite3].
Use a trusted, matching pre-migration copy with missing parents repaired first.
Never start a host on the result before reviewing queued deliveries.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

from companion_v2.storage.fk_quarantine import quote, verified_rows


def _decode(value):
    if isinstance(value, dict):
        return bytes.fromhex(value["__bytes_hex__"])
    return value


def recover(source: Path, batches: list[Path], output: Path | None = None) -> Counter:
    counts = Counter()
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for batch in batches:
            counts.update(item["table"] for item in verified_rows(batch, db))
        if output is None:
            return counts

        # Never replace the input or merge two copies with different revisions.
        output.touch(exist_ok=False, mode=0o600)
        try:
            with closing(sqlite3.connect(output)) as target:
                db.backup(target)
                target.execute("PRAGMA foreign_keys = ON")
                with target:
                    target.execute("BEGIN IMMEDIATE")
                    target.execute("PRAGMA defer_foreign_keys = ON")
                    for batch in batches:
                        for item in verified_rows(batch, target):
                            row = item["row"]
                            table = quote(item["table"])
                            names = ", ".join(quote(name) for name in row)
                            params = ", ".join("?" for _ in row)
                            target.execute(
                                f"INSERT INTO {table} ({names}) VALUES ({params})",
                                tuple(_decode(value) for value in row.values()),
                            )
                    if target.execute("PRAGMA foreign_key_check").fetchone():
                        raise ValueError("parent rows must be recovered first")
                    if target.execute("PRAGMA quick_check").fetchone() != ("ok",):
                        raise ValueError("recovered copy failed validation")
        except BaseException:
            output.unlink(missing_ok=True)
            raise
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("batch", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, help="create an offline copy, default is preview only")
    args = parser.parse_args()
    try:
        for table, count in sorted(recover(args.source, args.batch, args.output).items()):
            print(table, count)
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"recovery stopped ({type(error).__name__})\n")
