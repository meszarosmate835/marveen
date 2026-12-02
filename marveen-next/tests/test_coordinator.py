import asyncio
from pathlib import Path
import socket
import sys

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import ValidationError
from pytest import fixture, mark, raises
import uvicorn

from marveen_coordinator import adapters
from marveen_coordinator.config import Settings, ToolConfig
from marveen_coordinator.openapi import propose
from marveen_coordinator.server import create_app

AGENT_TOKEN = "a" * 43
OTHER_TOKEN = "b" * 43
AUDITOR_TOKEN = "c" * 43
INPUT = {
    "type": "object", "additionalProperties": False,
    "properties": {"text": {"type": "string"}}, "required": ["text"],
}


@fixture
def registry(tmp_path):
    principals = []
    for identity, tenant, role, token, tools in (
        ("dev", "alpha", "agent", AGENT_TOKEN, ["core__status", "example__read", "local__echo"]),
        ("external", "beta", "agent", OTHER_TOKEN, []),
        ("auditor", "alpha", "auditor", AUDITOR_TOKEN, []),
    ):
        token_file = tmp_path / identity
        token_file.write_text(token)
        principals.append(dict(id=identity, tenant=tenant, role=role, token_file=token_file, tools=tools))
    upstream_key = tmp_path / "upstream-key"
    upstream_key.write_text("test-upstream-secret")
    return {
        "audit_db": tmp_path / "audit.db",
        "principals": principals,
        "tools": [
            dict(name="core__status", risk="L0", integration="core", kind="local",
                 tenant="alpha", description="Status", enabled=True),
            dict(name="example__read", risk="L1", integration="example", kind="rest",
                 tenant="alpha", description="Read", path="/unit", input_schema=INPUT,
                 query=["text"], enabled=True),
            dict(name="local__echo", risk="L1", integration="local", kind="stdio",
                 tenant="alpha", description="Echo", upstream_tool="echo", input_schema=INPUT,
                 enabled=True),
            dict(name="example__disabled", risk="L1", integration="example", kind="rest",
                 tenant="alpha", description="Disabled", path="/disabled"),
        ],
        "rest": [dict(id="example", tenant="alpha", host="service.example.org", upstream_token_file=upstream_key)],
        "stdio": [dict(id="local", tenant="alpha", executable=sys.executable,
                       args=[str(Path(__file__).with_name("upstream_stdio.py").resolve())])],
    }


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_http_roles_and_limits(registry):
    async def exercise():
        app = create_app(Settings.model_validate(registry))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            assert (await client.get("/healthz")).json() == {"status": "ok"}
            console = await client.get("/admin/")
            assert console.status_code == 200 and "Coordinator overview" in console.text
            assert "frame-ancestors 'none'" in console.headers["Content-Security-Policy"]
            assert (await client.get("/admin/assets/index.html")).status_code == 404
            assert (await client.post("/mcp")).status_code == 401
            assert (await client.post("/mcp", headers=headers("z" * 43))).status_code == 401
            assert (await client.post("/mcp", headers=headers(AGENT_TOKEN), content=b"x" * (1024**2 + 1))).status_code == 413
            assert (await client.get("/admin/catalog", headers=headers(AGENT_TOKEN))).status_code == 403
            assert (await client.get("/admin/audit", headers=headers(AGENT_TOKEN))).status_code == 403
            response = await client.get("/admin/catalog", headers=headers(AUDITOR_TOKEN))
            assert response.status_code == 200
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json()["integrations"] == ["core", "example", "local"]
            assert {tool["name"] for tool in response.json()["tools"]} == {
                "core__status", "example__read", "example__disabled", "local__echo",
            }
            assert "test-upstream-secret" not in response.text

    asyncio.run(exercise())


def test_protocol_over_tcp_and_stdio(registry, monkeypatch):
    from marveen_coordinator import server as coordinator_server

    async def mock_rest(integration, tool, args):
        assert integration.host == "service.example.org"
        if args["text"] == "private condition":
            raise RuntimeError("test-upstream-secret")
        return {"text": args["text"]}

    monkeypatch.setattr(coordinator_server, "rest_call", mock_rest)
    settings = Settings.model_validate({**registry, "calls_per_minute": 5})

    async def exercise():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            base = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(create_app(settings), log_level="error", lifespan="on"))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(12):
                    while not server.started:
                        if task.done():
                            task.result()
                            raise RuntimeError("uvicorn failed before startup")
                        await asyncio.sleep(0.01)
                    async with httpx.AsyncClient(headers=headers(AGENT_TOKEN)) as client:
                        async with streamable_http_client(f"{base}/mcp", http_client=client) as (read, write, _):
                            async with ClientSession(read, write) as mcp:
                                init = await mcp.initialize()
                                assert init.serverInfo.name == "marveen-mcp-coordinator"
                                assert (await mcp.call_tool("core__status", {})).structuredContent == {"status": "ok"}
                                assert [tool.name for tool in (await mcp.list_tools()).tools] == [
                                    "core__status", "example__read", "local__echo",
                                ]
                                assert (await mcp.call_tool("example__disabled", {})).isError
                                result = await mcp.call_tool("local__echo", {"text": "works"})
                                assert result.structuredContent == {"text": "works"}
                                assert (await mcp.call_tool("example__read", {})).isError
                                assert (await mcp.call_tool("example__read", {"text": "accepted"})).structuredContent == {
                                    "text": "accepted",
                                }
                                result = await mcp.call_tool("example__read", {"text": "private condition"})
                                assert result.isError and "test-upstream-secret" not in result.model_dump_json()
                                assert (await mcp.call_tool("core__status", {})).content[0].text == "Call limit reached"
                    async with httpx.AsyncClient(headers=headers(OTHER_TOKEN)) as client:
                        async with streamable_http_client(f"{base}/mcp", http_client=client) as (read, write, _):
                            async with ClientSession(read, write) as mcp:
                                await mcp.initialize()
                                assert (await mcp.list_tools()).tools == []
                                assert (await mcp.call_tool("core__status", {})).content[0].text == "Tool unavailable"
                    async with httpx.AsyncClient(headers=headers(AUDITOR_TOKEN)) as client:
                        results = (await client.get(f"{base}/admin/audit")).json()["events"]
                        assert {item["status"] for item in results} >= {
                            "ok", "started", "invalid_input", "error", "limited", "denied",
                        }
                        assert all(item["caller"] == "dev" for item in results)
                        assert "private condition" not in str(results)
            finally:
                server.should_exit = True
                await task

    asyncio.run(exercise())


def test_public_address_selection_rejects_mixed_answers(monkeypatch):
    async def run():
        answers = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("8.8.8.8", 443))]

        async def fake_lookup(*args, **kwargs):
            return answers

        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", fake_lookup)
        assert await adapters.resolve_public_address("example.org") == "8.8.8.8"
        answers.append((socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443)))
        with raises(adapters.AdapterError):
            await adapters.resolve_public_address("example.org")

    asyncio.run(run())


@mark.parametrize("edit", [
    {"risk": "L3"}, {"path": "//another.example"}, {"path": "/v1/../secret"},
    {"output_schema": {"type": "object", "properties": {"x": {"$ref": "https://example.org/a"}}}},
])
def test_registry_rejects_unsafe_operations(registry, edit):
    with raises(ValidationError):
        ToolConfig.model_validate({**registry["tools"][1], **edit})


def test_openapi_only_proposes_selected_get():
    document = {
        "openapi": "3.1.0", "servers": [{"url": "https://ignored.invalid"}],
        "paths": {"/items/{id}": {"get": {
            "parameters": [{"in": "path", "name": "id", "schema": {"type": "integer"}}],
            "responses": {"200": {"content": {"application/json": {"schema": {"type": "object"}}}}},
        }}, "/items": {"post": {"responses": {}}}},
    }
    proposals = propose(document, tenant="alpha", integration="inventory", selections={"/items/{id}": "get"})
    assert len(proposals) == 1
    assert proposals[0].name == "inventory__get"
    assert proposals[0].enabled is False
    assert proposals[0].risk == "L1"
    with raises(KeyError):
        propose(document, tenant="alpha", integration="inventory", selections={"/items": "create"})
