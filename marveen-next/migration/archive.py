"""Validate and archive selected Marveen SQLite records from a clean snapshot."""

import argparse
import base64
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3

TABLE_KEYS = {
    "agent_messages": ("id",),
    "approvals": ("id",),
    "conversation_log": ("id",),
    "kanban_card_blockers": ("card_id", "blocker_id"),
    "kanban_cards": ("id",),
    "memories": ("id",),
    "scheduled_tasks": ("id",),
    "sessions": ("chat_id",),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    imported INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    legacy_table TEXT NOT NULL,
    legacy_key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE (source_id, legacy_table, legacy_key, fingerprint)
);
"""


def snapshot_connection(path: Path) -> sqlite3.Connection:
    path = path.resolve(strict=True)
    if any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("use a clean SQLite snapshot with no journal sidecars")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    connection.execute("PRAGMA trusted_schema = OFF")
    connection.row_factory = sqlite3.Row
    return connection


def archive_connection(path: Path, *, dry_run: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:" if dry_run else path)
    if dry_run and path.exists():
        uri = path.resolve(strict=True).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as existing:
            existing.backup(connection)
    connection.execute("PRAGMA trusted_schema = OFF")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def encode_value(value):
    if isinstance(value, bytes):
        return {"encoding": "base64", "value": base64.b64encode(value).decode()}
    return value


def import_records(source: Path, archive: Path, source_id: str, selected: list[str], dry_run: bool) -> dict:
    if source.resolve() == archive.resolve() or (archive.exists() and source.samefile(archive)):
        raise ValueError("source and archive must be different files")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,62}", source_id):
        raise ValueError("source ID must be stable and contain only lowercase letters, digits, dot, dash or underscore")
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= TABLE_KEYS.keys():
        raise ValueError("select distinct supported tables")
    if not dry_run and not archive.exists():
        archive.touch(mode=0o600, exist_ok=False)
    with closing(snapshot_connection(source)) as snapshot, closing(
        archive_connection(archive, dry_run=dry_run)
    ) as target, target:
        present = {
            row["name"] for row in snapshot.execute("PRAGMA table_list")
            if row["type"] == "table" and row["schema"] == "main" and not row["name"].startswith("sqlite_")
        }
        absent = set(selected) - present
        if absent:
            raise ValueError(f"selected tables missing from snapshot: {', '.join(sorted(absent))}")
        target.executescript(SCHEMA)
        target.execute("BEGIN IMMEDIATE")
        batch = target.execute(
            "INSERT INTO batches(source_id, created_at, imported) VALUES (?, ?, 0)",
            (source_id, datetime.now(timezone.utc).isoformat()),
        ).lastrowid
        reports = {}
        for table in sorted(selected):
            key_fields = TABLE_KEYS[table]
            indexes = sorted(
                (row["pk"], row["name"]) for row in snapshot.execute(f'PRAGMA table_info("{table}")') if row["pk"]
            )
            if tuple(name for _, name in indexes) != key_fields:
                raise ValueError(f"unexpected primary key in {table}")
            imported = duplicates = 0
            for row in snapshot.execute(f'SELECT * FROM "{table}"'):
                key = [row[field] for field in key_fields]
                if any(type(value) not in (int, str) or value == "" for value in key):
                    raise ValueError(f"invalid record key in {table}")
                data = {field: encode_value(row[field]) for field in row.keys()}
                payload = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False)
                result = target.execute(
                    "INSERT INTO records(batch_id, source_id, legacy_table, legacy_key, fingerprint, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(source_id, legacy_table, legacy_key, fingerprint) DO NOTHING",
                    (batch, source_id, table, json.dumps(key), sha256(payload.encode()).hexdigest(), payload),
                )
                imported += result.rowcount
                duplicates += 1 - result.rowcount
            reports[table] = {"imported": imported, "duplicates": duplicates}
        total = sum(report["imported"] for report in reports.values())
        if dry_run or total == 0:
            target.rollback()
            batch = None
        else:
            target.execute("UPDATE batches SET imported = ? WHERE id = ?", (total, batch))
    return {
        "batch": batch, "dry_run": dry_run, "tables": reports,
        "unselected_supported": sorted((present & TABLE_KEYS.keys()) - set(selected)),
        "unsupported": sorted(present - TABLE_KEYS.keys()),
    }


def rollback(archive: Path, batch_id: int) -> None:
    with closing(archive_connection(archive.resolve(strict=True))) as target, target:
        target.execute("BEGIN IMMEDIATE")
        latest = target.execute("SELECT max(id) FROM batches").fetchone()[0]
        if latest != batch_id:
            raise ValueError("only the latest archived batch can be rolled back")
        target.execute("DELETE FROM batches WHERE id = ?", (batch_id,))


def search(archive: Path, source_id: str, term: str) -> list:
    if not term.strip() or len(term) > 256:
        raise ValueError("search term must contain 1 to 256 characters")
    uri = archive.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as target:
        return [
            {"table": table, "legacy_key": json.loads(key), "record": json.loads(payload)}
            for table, key, payload in target.execute(
                "SELECT legacy_table, legacy_key, payload FROM records "
                "WHERE source_id = ? AND instr(lower(payload), lower(?)) > 0 ORDER BY id DESC LIMIT 50",
                (source_id, term),
            )
        ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingest = commands.add_parser("import")
    ingest.add_argument("source", type=Path)
    ingest.add_argument("archive", type=Path)
    ingest.add_argument("--source-id", required=True)
    ingest.add_argument("--table", action="append", required=True, choices=sorted(TABLE_KEYS))
    ingest.add_argument("--dry-run", action="store_true")
    undo = commands.add_parser("rollback")
    undo.add_argument("archive", type=Path)
    undo.add_argument("batch", type=int)
    lookup = commands.add_parser("search")
    lookup.add_argument("archive", type=Path)
    lookup.add_argument("--source-id", required=True)
    lookup.add_argument("term")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "import":
            result = import_records(args.source, args.archive, args.source_id, args.table, args.dry_run)
        elif args.command == "rollback":
            rollback(args.archive, args.batch)
            result = {"rolled_back": args.batch}
        else:
            result = search(args.archive, args.source_id, args.term)
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Archive operation failed: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
