import asyncio

import httpx
import pytest

from marveen_coordinator.console_auth import ConsoleAuth
from marveen_coordinator.config import Settings
from marveen_coordinator.server import create_app


def test_console_requires_password_setup_and_enforces_session_scope(tmp_path):
    async def exercise():
        key = tmp_path / "key"
        key.write_text("a" * 43)
        settings = Settings.model_validate({
            "audit_db": tmp_path / "audit.db",
            "principals": [{"id": "staging_agent", "tenant": "staging", "role": "agent", "token_file": key}],
            "tools": [],
        })
        app = create_app(settings, admin_tenant="staging")
        auth = ConsoleAuth(tmp_path / "console-auth.sqlite", "staging")
        base = "http://192.168.78.249:18765"
        origin = {"Origin": base}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base) as client:
            credentials = {"username": "admin", "password": "admin"}
            assert (await client.get("/admin/login")).json() == {"password_login": True}
            assert (await client.post("/admin/login", headers=origin, json=credentials)).status_code == 409
            assert (await client.get("/admin/catalog")).status_code == 401
            with pytest.raises(ValueError):
                auth.change_password("wrong", "first-fixture-password")
            auth.change_password("admin", "first-fixture-password")
            assert (await client.post("/admin/login", headers=origin, json=credentials)).status_code == 401
            credentials["password"] = "first-fixture-password"
            assert (await client.post("/admin/login", headers={"Origin": "http://elsewhere.test"},
                                      json=credentials)).status_code == 403
            log_in = await client.post("/admin/login", headers=origin, json=credentials)
            assert log_in.status_code == 200 and "HttpOnly" in log_in.headers["set-cookie"]
            assert (await client.get("/admin/catalog")).json()["tenant"] == "staging"
            assert (await client.post("/mcp")).status_code == 401
            assert (await client.post("/admin/logout", headers=origin)).status_code == 200
            assert (await client.get("/admin/catalog")).status_code == 401
            assert (await client.post("/admin/login", headers=origin, json=credentials)).status_code == 200
            auth.change_password("first-fixture-password", "second-fixture-password")
            assert (await client.get("/admin/catalog")).status_code == 401

    asyncio.run(exercise())
