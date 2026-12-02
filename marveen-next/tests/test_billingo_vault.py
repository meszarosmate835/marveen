import asyncio

from cryptography.fernet import Fernet
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from marveen_coordinator.config import Settings
from marveen_coordinator import server


def test_dashboard_billingo_vault_and_live_mcp_catalog(tmp_path, monkeypatch):
    vault_key = tmp_path / "master.key"
    vault_key.write_bytes(Fernet.generate_key())
    principals = []
    for identity, tenant, role, letter in (
        ("operator", "staging", "administrator", "a"),
        ("developer", "staging", "agent", "b"),
        ("reviewer", "staging", "agent", "c"),
        ("other", "other", "agent", "d"),
    ):
        token = tmp_path / f"{identity}.token"
        token.write_text(letter * 43)
        principals.append(dict(id=identity, tenant=tenant, role=role, token_file=token))
    settings = Settings.model_validate(dict(principals=principals, tools=[], audit_db=tmp_path / "audit.db"))
    base = "http://127.0.0.1:18765"
    connection = "/admin/integrations/billingo"
    key = "test-billingo-private-key"
    rotated = "test-billingo-rotated-key"
    upstream_calls = []

    async def mock_billingo(integration, tool, args, *, secret):
        assert integration.host == "api.billingo.hu" and integration.upstream_token_file is None
        upstream_calls.append((tool.name, args, secret))
        return {"data": [], "total": 0}

    def bearer(letter):
        return {"Authorization": f"Bearer {letter * 43}"}

    monkeypatch.setattr(server, "rest_call", mock_billingo)

    async def exercise():
        app = server.create_app(settings, vault_key_file=vault_key)
        wire = httpx.ASGITransport(app=app)

        async def mcp_names(letter, *, invoke=False):
            async with httpx.AsyncClient(transport=wire, headers=bearer(letter)) as client:
                async with streamable_http_client(base + "/mcp", http_client=client) as (read, write, _):
                    async with ClientSession(read, write) as mcp:
                        await mcp.initialize()
                        tools = (await mcp.list_tools()).tools
                        if invoke:
                            result = await mcp.call_tool("billingo__list_documents", {"page": 1})
                            assert not result.isError and result.structuredContent == {"data": [], "total": 0}
                        return {tool.name for tool in tools}

        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=wire, base_url=base) as client:
                assert await mcp_names("b") == set()
                assert (await client.get(connection)).status_code == 401
                assert (await client.get(connection, headers=bearer("b"))).status_code == 403
                admin = {**bearer("a"), "Origin": base}
                assert (await client.post(connection, headers=admin, json={
                    "principal": "other", "api_key": key,
                })).status_code == 400
                unencrypted_lan = "http://192.168.78.249:18765"
                assert (await client.post(unencrypted_lan + connection,
                                          headers={**bearer("a"), "Origin": unencrypted_lan},
                                          json={"principal": "developer", "api_key": key})).status_code == 403
                saved = await client.post(connection, headers=admin, json={"principal": "developer", "api_key": key})
                assert saved.status_code == 200 and saved.json()["principal"] == "developer"
                assert key not in saved.text
                assert key.encode() not in (tmp_path / "integration-vault.sqlite").read_bytes()
                assert len(await mcp_names("b", invoke=True)) == 12
                assert await mcp_names("c") == set()
                assert await mcp_names("d") == set()
                assert upstream_calls[-1][2] == key
                refreshed = server.create_app(settings, vault_key_file=vault_key)
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=refreshed), base_url=base) as check:
                    assert (await check.get(connection, headers=bearer("a"))).json()["configured"]
                saved = await client.post(connection, headers=admin, json={
                    "principal": "reviewer", "api_key": rotated,
                })
                assert saved.status_code == 200
                assert await mcp_names("b") == set()
                assert len(await mcp_names("c", invoke=True)) == 12
                assert upstream_calls[-1][2] == rotated
                assert (await client.delete(connection, headers=admin)).status_code == 200
                assert await mcp_names("c") == set()

    asyncio.run(exercise())
