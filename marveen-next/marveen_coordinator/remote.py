"""Remote MCP transport constrained to one reviewed HTTPS origin."""

from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client

from .adapters import AdapterError, MAX_OUTPUT_BYTES, proxy_result, read_secret, resolve_public_address
from .config import RemoteIntegration, ToolConfig


class LimitedStream(httpx.AsyncByteStream):
    def __init__(self, stream: httpx.AsyncByteStream):
        self.stream = stream

    async def __aiter__(self):
        size = 0
        async for chunk in self.stream:
            size += len(chunk)
            if size > MAX_OUTPUT_BYTES:
                raise AdapterError("upstream MCP response too large")
            yield chunk

    async def aclose(self):
        await self.stream.aclose()


class PinnedTransport(httpx.AsyncBaseTransport):
    def __init__(self, host: str, address: str):
        self.host = host
        self.address = address
        self.transport = httpx.AsyncHTTPTransport(trust_env=False)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (request.url.scheme != "https" or request.url.host != self.host
                or request.url.port not in (None, 443) or request.url.userinfo):
            raise AdapterError("upstream MCP origin rejected")
        headers = request.headers.copy()
        headers["Host"] = self.host
        headers["Accept-Encoding"] = "identity"
        pinned = httpx.Request(
            request.method, request.url.copy_with(host=self.address),
            headers=headers, stream=request.stream,
            extensions={**request.extensions, "sni_hostname": self.host},
        )
        response = await self.transport.handle_async_request(pinned)
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            await response.aclose()
            raise AdapterError("unsupported MCP content encoding")
        response.stream = LimitedStream(response.stream)
        return response

    async def aclose(self):
        await self.transport.aclose()


@asynccontextmanager
async def remote_session(integration: RemoteIntegration, timeout: float):
    host = integration.host
    transport = PinnedTransport(host, await resolve_public_address(host))
    url = f"https://{host}{integration.path}"
    headers = {}
    if integration.upstream_token_file:
        secret = read_secret(integration.upstream_token_file)
        if integration.authentication == "bearer":
            headers["Authorization"] = f"Bearer {secret}"
        else:
            headers["X-API-KEY"] = secret

    def client_factory(**kwargs):
        return httpx.AsyncClient(
            headers=headers, timeout=timeout, transport=transport,
            follow_redirects=False, trust_env=False,
        )

    if integration.transport == "sse":
        connection = sse_client(url, httpx_client_factory=client_factory)
        async with connection as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            yield session
    else:
        async with client_factory() as client:
            connection = streamable_http_client(url, http_client=client)
            async with connection as (read, write, _), ClientSession(read, write) as session:
                await session.initialize()
                yield session


async def remote_call(integration: RemoteIntegration, tool: ToolConfig, args: dict) -> dict:
    async with remote_session(integration, tool.timeout) as session:
        result = await session.call_tool(tool.upstream_tool, args)
    return proxy_result(result)
