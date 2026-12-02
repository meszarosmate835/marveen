import asyncio
import base64
import ipaddress
import json
import re
import socket
from pathlib import Path
from typing import Any

import httpx
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from .config import PLACEHOLDER, RestIntegration, StdioIntegration, ToolConfig

MAX_OUTPUT_BYTES = 256 * 1024
MAX_PDF_BYTES = 1024 * 1024
MAX_PDF_RESULT_BYTES = 4 * ((MAX_PDF_BYTES + 2) // 3) + 1024
PATH_VALUE = re.compile(r"[A-Za-z0-9_-]{1,128}")


class AdapterError(Exception):
    pass


def read_secret(path: Path) -> str:
    with path.open(encoding="utf-8") as file:
        value = file.read(4097).strip()
    if not value or len(value) > 4096 or not value.isascii() or any(char.isspace() for char in value):
        raise ValueError("invalid secret file")
    return value


async def resolve_public_address(host: str) -> str:
    endpoints = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = {ipaddress.ip_address(endpoint[4][0]) for endpoint in endpoints}
    if not addresses or any(
        not address.is_global or address.is_multicast or address.is_reserved
        or isinstance(address, ipaddress.IPv6Address) and (
            address.ipv4_mapped is not None or address.sixtofour is not None
            or address.teredo is not None
        )
        for address in addresses
    ):
        raise AdapterError("upstream address rejected")
    return str(min(addresses, key=lambda address: (address.version, int(address))))


async def rest_call(
    integration: RestIntegration, tool: ToolConfig, args: dict[str, Any], *, secret: str | None = None, pdf_limit: int = MAX_PDF_BYTES,
) -> dict:
    def field(match: re.Match) -> str:
        value = args[match[1]]
        if type(value) not in (str, int) or not PATH_VALUE.fullmatch(str(value)):
            raise AdapterError("invalid path argument")
        return str(value)

    path = PLACEHOLDER.sub(field, tool.path or "")
    host = integration.host
    ip = await resolve_public_address(host)
    authority = f"[{ip}]" if ":" in ip else ip
    pdf = tool.response_format == "pdf"
    accept = "application/pdf, application/json" if pdf else "application/json"
    headers = {"Host": host, "Accept": accept, "Accept-Encoding": "identity"}
    if secret is None and integration.upstream_token_file:
        secret = read_secret(integration.upstream_token_file)
    if secret is not None:
        if integration.authentication == "bearer":
            headers["Authorization"] = f"Bearer {secret}"
        else:
            headers["X-API-KEY"] = secret

    params = {}
    for key in tool.query:
        if key in args:
            value = args[key]
            if type(value) not in (str, int, float, bool) or len(str(value)) > 2048:
                raise AdapterError("invalid query argument")
            params[key] = value

    async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
        async with client.stream(
            "GET", f"https://{authority}{path}", params=params, headers=headers,
            extensions={"sni_hostname": host}, timeout=tool.timeout,
        ) as response:
            response.raise_for_status()
            if pdf and response.status_code == 202:
                return {"status": "pending"}
            if pdf and (
                response.status_code != 200
                or response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/pdf"
            ):
                raise AdapterError("upstream returned an invalid PDF response")
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise AdapterError("unsupported content encoding")
            limit = pdf_limit if pdf else MAX_OUTPUT_BYTES
            body = bytearray()
            async for chunk in response.aiter_raw(chunk_size=8192):
                if len(body) + len(chunk) > limit:
                    raise AdapterError("upstream response too large")
                body.extend(chunk)
    if pdf:
        if not body.startswith(b"%PDF-"):
            raise AdapterError("upstream returned an invalid PDF document")
        return {"status": "ready", "mime_type": "application/pdf", "base64": base64.b64encode(body).decode("ascii")}
    payload = json.loads(body)
    if tool.response_format == "json_array":
        if not isinstance(payload, list):
            raise AdapterError("upstream response must be a JSON array")
        return {"items": payload}
    return payload


async def stdio_call(integration: StdioIntegration, tool: ToolConfig, args: dict[str, Any]) -> dict:
    # MCP adds a small platform default environment. Drop the coordinator process
    # environment at deployment and pass only the integration's explicit secret files.
    params = StdioServerParameters(
        command=str(integration.executable), args=list(integration.args),
        env={key: read_secret(path) for key, path in integration.environment_files.items()},
    )
    with open("/dev/null", "w", encoding="utf-8") as stderr:
        async with stdio_client(params, errlog=stderr) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool.upstream_tool, args)
    return proxy_result(result)


def proxy_result(result: types.CallToolResult) -> dict:
    if result.isError:
        raise AdapterError("upstream tool failed")
    if result.structuredContent is not None:
        return result.structuredContent
    if len(result.content) == 1 and result.content[0].type == "text":
        return {"text": result.content[0].text}
    raise AdapterError("unsupported upstream output")
