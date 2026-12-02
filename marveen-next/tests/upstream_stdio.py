import asyncio

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

server = Server("test-read-only")


@server.list_tools()
async def list_tools():
    return [types.Tool(name="echo", inputSchema={
        "type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
    })]


@server.call_tool()
async def echo(name: str, arguments: dict):
    if name != "echo":
        raise RuntimeError("unexpected upstream tool")
    return {"text": arguments["text"]}


async def main():
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


asyncio.run(main())
