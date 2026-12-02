from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

CLI = Path(__file__).resolve().parents[1] / "migration" / "archive.py"


def run(*args, check=True):
    return subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True, check=check)


def test_archive_dry_run_incremental_search_and_rollback(tmp_path):
    source, archive = tmp_path / "legacy.sqlite", tmp_path / "history.sqlite"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("CREATE TABLE sessions (chat_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, updated_at INTEGER)")
        db.execute("CREATE TABLE conversation_log (id INTEGER PRIMARY KEY, text TEXT, evidence BLOB)")
        db.execute("CREATE TABLE auth_sessions (token TEXT)")
        db.execute("INSERT INTO sessions VALUES ('chat42', 'session-original', 12)")
        db.execute("INSERT INTO conversation_log VALUES (1, 'sample archived message', x'BEEF')")
    snapshot_bytes = source.read_bytes()
    options = ["--source-id", "legacy", "--table", "sessions", "--table", "conversation_log"]
    preview = json.loads(run("import", source, archive, *options, "--dry-run").stdout)
    assert not archive.exists()
    assert preview["batch"] is None
    assert preview["unsupported"] == ["auth_sessions"]
    assert preview["tables"]["conversation_log"] == {"imported": 1, "duplicates": 0}
    first = json.loads(run("import", source, archive, *options).stdout)
    assert first["batch"] == 1
    assert source.read_bytes() == snapshot_bytes

    with closing(sqlite3.connect(source)) as db, db:
        db.execute("UPDATE sessions SET session_id = 'session-updated', updated_at = 13")
    archive_bytes = archive.read_bytes()
    preview = json.loads(run("import", source, archive, *options, "--dry-run").stdout)
    assert preview["tables"]["sessions"] == {"imported": 1, "duplicates": 0}
    assert preview["tables"]["conversation_log"] == {"imported": 0, "duplicates": 1}
    assert archive.read_bytes() == archive_bytes

    second = json.loads(run("import", source, archive, *options).stdout)
    assert second["batch"] == 2
    repeated = json.loads(run("import", source, archive, *options).stdout)
    assert repeated["batch"] is None
    result = json.loads(run("search", archive, "--source-id", "legacy", "archived message").stdout)
    assert result[0]["record"]["evidence"] == {"encoding": "base64", "value": "vu8="}
    assert json.loads(run("search", archive, "--source-id", "another", "archived message").stdout) == []
    assert run("rollback", archive, "1", check=False).returncode == 1
    assert json.loads(run("rollback", archive, "2").stdout) == {"rolled_back": 2}
    assert json.loads(run("search", archive, "--source-id", "legacy", "session-updated").stdout) == []
    assert len(json.loads(run("search", archive, "--source-id", "legacy", "session-original").stdout)) == 1


def test_archive_rejects_live_journal_and_primary_key_mismatch(tmp_path):
    source, archive = tmp_path / "legacy.sqlite", tmp_path / "history.sqlite"
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("CREATE TABLE scheduled_tasks (wrong_id TEXT PRIMARY KEY)")
    command = ["import", source, archive, "--source-id", "legacy", "--table", "scheduled_tasks", "--dry-run"]
    journal = tmp_path / "legacy.sqlite-wal"
    journal.touch()
    assert "journal sidecars" in run(*command, check=False).stderr
    journal.unlink()
    assert "unexpected primary key" in run(*command, check=False).stderr
    assert not archive.exists()
