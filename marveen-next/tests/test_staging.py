import json
from pathlib import Path
import sqlite3
import subprocess
import sys

BASE = Path(__file__).resolve().parents[1]


def test_profile_generation(tmp_path):
    root = tmp_path / "fleet"
    command = [
        sys.executable, BASE / "hermes/render_profiles.py", root,
        "--codex-model", "test-codex", "--mistral-model", "test-mistral", "--enable-mcp", "developer",
    ]
    subprocess.run(command, check=True)
    profiles = root / "profiles"
    assert len(list(profiles.iterdir())) == 12
    developer = json.loads((profiles / "developer/config.yaml").read_text())
    reviewer = json.loads((profiles / "reviewer/config.yaml").read_text())
    assert developer["model"] == {"provider": "openai-codex", "default": "test-codex"}
    assert reviewer["model"] == {"provider": "custom:mistral", "default": "test-mistral"}
    assert developer["mcp_servers"]["marveen"]["headers"]["Authorization"].endswith("{MARVEEN_MCP_TOKEN}")
    assert "mcp_servers" not in reviewer
    assert developer["fallback_providers"] == reviewer["fallback_providers"] == []
    assert developer["terminal"]["cwd"] != reviewer["terminal"]["cwd"]
    assert subprocess.run(command, capture_output=True).returncode == 2


def test_backup_includes_wal_and_preserves_existing_destination(tmp_path):
    source, snapshot = tmp_path / "source.sqlite", tmp_path / "snapshot.sqlite"
    command = [sys.executable, BASE / "deployment/backup-audit.py", source, snapshot]
    with sqlite3.connect(source) as live:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("CREATE TABLE sample (value TEXT)")
        live.execute("INSERT INTO sample VALUES ('committed event')")
        live.commit()
        subprocess.run(command, check=True)
        assert live.execute("SELECT value FROM sample").fetchall() == [("committed event",)]
    with sqlite3.connect(snapshot) as restored:
        assert restored.execute("SELECT value FROM sample").fetchall() == [("committed event",)]
    assert subprocess.run(command, capture_output=True).returncode == 1
