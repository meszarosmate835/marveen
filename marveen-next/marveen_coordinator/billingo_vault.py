"""Encrypted Billingo credentials and the tenant-scoped MCP grant."""

from contextlib import closing
from pathlib import Path
import sqlite3

from cryptography.fernet import Fernet

from .adapters import read_secret


class EncryptedConnectionStore:
    def __init__(self, path: Path, key_file: Path, integration: str):
        if integration not in {"billingo", "google_drive"}:
            raise ValueError("Unsupported integration vault")
        self.table = f"{integration}_connection"
        self.path = path
        self.cipher = Fernet(read_secret(key_file).encode("ascii"))
        path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.table} (
                    tenant TEXT PRIMARY KEY,
                    principal TEXT NOT NULL,
                    ciphertext BLOB NOT NULL
                )
            """)

    def principal(self, tenant: str) -> str | None:
        with closing(sqlite3.connect(self.path)) as db:
            record = db.execute(
                f"SELECT principal FROM {self.table} WHERE tenant = ?", (tenant,),
            ).fetchone()
        return record[0] if record else None

    def save(self, tenant: str, principal: str, key: str) -> None:
        ciphertext = self.cipher.encrypt(key.encode("utf-8"))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(f"""
                INSERT INTO {self.table} (tenant, principal, ciphertext) VALUES (?, ?, ?)
                ON CONFLICT(tenant) DO UPDATE SET principal=excluded.principal, ciphertext=excluded.ciphertext
            """, (tenant, principal, ciphertext))

    def secret(self, tenant: str, principal: str) -> str | None:
        with closing(sqlite3.connect(self.path)) as db:
            record = db.execute(
                f"SELECT ciphertext FROM {self.table} WHERE tenant = ? AND principal = ?",
                (tenant, principal),
            ).fetchone()
        return self.cipher.decrypt(record[0]).decode("utf-8") if record else None

    def remove(self, tenant: str) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(f"DELETE FROM {self.table} WHERE tenant = ?", (tenant,))


class BillingoVault(EncryptedConnectionStore):
    def __init__(self, path: Path, key_file: Path):
        super().__init__(path, key_file, "billingo")

    def save(self, tenant: str, principal: str, key: str) -> None:
        if not 1 <= len(key) <= 1024 or not key.isascii() or any(not 33 <= ord(char) <= 126 for char in key):
            raise ValueError("Invalid Billingo API key format.")
        super().save(tenant, principal, key)
