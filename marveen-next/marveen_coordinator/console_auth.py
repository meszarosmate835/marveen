"""Password and session storage for the coordinator's built-in administrator."""

import hashlib
import hmac
from contextlib import closing
from pathlib import Path
import re
import secrets
import sqlite3
import time
from typing import NamedTuple

SESSION_SECONDS = 8 * 60 * 60
SESSION_COOKIE = "marveen_console"
USERNAME = "admin"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


class AdminIdentity(NamedTuple):
    tenant: str
    role: str = "administrator"


def password_digest(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=192 * 1024**2)


class ConsoleAuth:
    def __init__(self, path: Path, tenant: str):
        self.path = path
        self.identity = AdminIdentity(tenant)
        self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS console_admin (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    salt BLOB NOT NULL,
                    digest BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS console_session (
                    token_digest BLOB PRIMARY KEY,
                    expires INTEGER NOT NULL
                );
            """)

    def credential(self) -> tuple[bytes, bytes] | None:
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT salt, digest FROM console_admin").fetchone()

    def change_password(self, current: str, new: str) -> None:
        if not 12 <= len(new) <= 128 or new == current:
            raise ValueError("use a different password with 12 to 128 characters")
        credential = self.credential()
        if credential:
            valid = 1 <= len(current) <= 128 and hmac.compare_digest(
                password_digest(current, credential[0]), credential[1],
            )
        else:
            valid = current == "admin"
        if not valid:
            raise ValueError("the current password is incorrect")
        salt = secrets.token_bytes(16)
        digest = password_digest(new, salt)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT salt, digest FROM console_admin").fetchone() != credential:
                raise ValueError("the administrator password changed during this request")
            db.execute("INSERT OR REPLACE INTO console_admin VALUES (1, ?, ?)", (salt, digest))
            db.execute("DELETE FROM console_session")

    def login(self, username: str, password: str) -> str | None:
        credential = self.credential()
        if not credential or username != USERNAME or not 1 <= len(password) <= 128:
            return None
        if not hmac.compare_digest(password_digest(password, credential[0]), credential[1]):
            return None
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT salt, digest FROM console_admin").fetchone() != credential:
                return None
            db.execute("DELETE FROM console_session WHERE expires <= ?", (now,))
            db.execute("INSERT INTO console_session VALUES (?, ?)", (self.token_digest(token), now + SESSION_SECONDS))
        return token

    @staticmethod
    def token_digest(token: str) -> bytes:
        return hashlib.sha256(token.encode()).digest()

    def authenticate(self, token: str) -> AdminIdentity | None:
        if not TOKEN.fullmatch(token):
            return None
        with closing(sqlite3.connect(self.path)) as db:
            match = db.execute(
                "SELECT 1 FROM console_session WHERE token_digest = ? AND expires > ?",
                (self.token_digest(token), int(time.time())),
            ).fetchone()
        return self.identity if match else None

    def logout(self, token: str) -> None:
        if TOKEN.fullmatch(token):
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM console_session WHERE token_digest = ?", (self.token_digest(token),))
