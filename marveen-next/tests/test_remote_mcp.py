import asyncio
import json

import httpx
import pytest

from marveen_coordinator import remote
from marveen_coordinator.adapters import AdapterError, MAX_OUTPUT_BYTES
from marveen_coordinator.config import RemoteIntegration, ToolConfig


class EventStream(httpx.AsyncByteStream):
    def __init__(self, replies, endpoint="/messages"):
        self.replies = replies
        self.endpoint = endpoint

    async def __aiter__(self):
        yield f"event: endpoint\ndata: {self.endpoint}\n\n".encode()
        while True:
            result = await self.replies.get()
            yield b"event: message\ndata: " + json.dumps(result).encode() + b"\n\n"


@pytest.mark.parametrize("transport", ["streamable-http", "sse"])
def test_remote_mcp_session_is_pinned_and_authenticated(monkeypatch, tmp_path, transport):
    credential = tmp_path / "upstream.token"
    credential.write_text("test-only-upstream")
    integration = RemoteIntegration(
        id="knowledge", tenant="safe", host="mcp.example.org", path="/mcp",
        upstream_token_file=credential, transport=transport,
    )
    tool = ToolConfig(
        name="knowledge__get", tenant="safe", kind="remote", integration="knowledge",
        risk="L1", upstream_tool="get_record", description="Look up an example record.",
    )
    requests = []

    async def exercise():
        replies = asyncio.Queue()

        async def handler(request):
            requests.append(request)
            assert request.url.host == "8.8.8.8"
            assert request.headers["Host"] == "mcp.example.org"
            assert request.extensions["sni_hostname"] == "mcp.example.org"
            assert request.headers["Authorization"] == "Bearer test-only-upstream"
            assert request.headers["Accept-Encoding"] == "identity"
            if request.method == "GET":
                if transport == "sse":
                    return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                          stream=EventStream(replies))
                return httpx.Response(405)
            message = json.loads(request.content)
            if "id" not in message:
                return httpx.Response(202)
            method = message["method"]
            if method == "initialize":
                result = {
                    "protocolVersion": message["params"]["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fixture", "version": "1"},
                }
            elif method == "tools/list":
                result = {"tools": [{"name": "get_record", "inputSchema": {"type": "object"}}]}
            else:
                assert method == "tools/call"
                assert message["params"] == {"name": "get_record", "arguments": {}}
                result = {"content": [{"type": "text", "text": "record"}]}
            reply = {"jsonrpc": "2.0", "id": message["id"], "result": result}
            if transport == "sse":
                assert request.url.path == "/messages"
                await replies.put(reply)
                return httpx.Response(202)
            assert request.url.path == "/mcp"
            body = json.dumps(reply).encode()
            return httpx.Response(200, headers={"Content-Type": "application/json"}, stream=httpx.ByteStream(body))

        async def address(host):
            assert host == "mcp.example.org"
            return "8.8.8.8"

        monkeypatch.setattr(remote, "resolve_public_address", address)
        monkeypatch.setattr(remote.httpx, "AsyncHTTPTransport", lambda **kwargs: httpx.MockTransport(handler))
        async with asyncio.timeout(3):
            assert await remote.remote_call(integration, tool, {}) == {"text": "record"}
        assert len(requests) >= 3

    asyncio.run(exercise())


def test_pinned_transport_rejects_another_origin_and_bounds_output(monkeypatch):
    async def exercise():
        host = "mcp.example.org"
        body = b"x" * (MAX_OUTPUT_BYTES + 1)
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, stream=httpx.ByteStream(body))

        monkeypatch.setattr(remote.httpx, "AsyncHTTPTransport", lambda **kwargs: httpx.MockTransport(handler))
        transport = remote.PinnedTransport(host, "8.8.8.8")
        async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
            with pytest.raises(AdapterError, match="origin rejected"):
                await client.get("https://unapproved.example.org/mcp")
            assert requests == []
            with pytest.raises(AdapterError, match="response too large"):
                await client.get(f"https://{host}/mcp")
            assert len(requests) == 1

    asyncio.run(exercise())
