from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS tool_audit (
                    sequence INTEGER PRIMARY KEY,
                    correlation_id TEXT NOT NULL,
                    caller TEXT NOT NULL,
                    tenant TEXT NOT NULL,
                    tool TEXT NOT NULL,
                    integration TEXT,
                    recorded_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    approval_ref TEXT
                )
            """)

    def record(self, correlation_id, principal, tool, integration, status, duration_ms):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                """INSERT INTO tool_audit
                   (correlation_id, caller, tenant, tool, integration, recorded_at, status, duration_ms)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (correlation_id, principal.id, principal.tenant, tool, integration,
                 datetime.now(timezone.utc).isoformat(), status, duration_ms),
            )

    def recent(self, tenant: str) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [
                dict(row) for row in db.execute(
                    "SELECT * FROM tool_audit WHERE tenant = ? ORDER BY sequence DESC LIMIT 50",
                    (tenant,),
                )
            ]
