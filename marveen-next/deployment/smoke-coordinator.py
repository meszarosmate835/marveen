"""Run inside the staging container using the example registry and local secret mounts."""

import asyncio
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = "http://127.0.0.1:8000"


def credentials(identity: str) -> dict[str, str]:
    token = Path(f"/config/{identity}.token").read_text().strip()
    return {"Authorization": f"Bearer {token}"}


async def main():
    async with httpx.AsyncClient(headers=credentials("developer")) as client:
        async with streamable_http_client(f"{BASE}/mcp", http_client=client) as (read, write, _):
            async with ClientSession(read, write) as mcp:
                server = await mcp.initialize()
                assert server.serverInfo.name == "marveen-mcp-coordinator"
                assert [tool.name for tool in (await mcp.list_tools()).tools] == ["core__status"]
                result = await mcp.call_tool("core__status", {})
                assert not result.isError and result.structuredContent == {"status": "ok"}
    async with httpx.AsyncClient(headers=credentials("operator")) as client:
        response = await client.get(f"{BASE}/admin/audit")
        response.raise_for_status()
        assert {event["status"] for event in response.json()["events"]} >= {"started", "ok"}
    print("MCP negotiation, tool discovery, invocation and audit verified")


asyncio.run(main())
