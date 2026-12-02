from collections import defaultdict, deque
from contextlib import asynccontextmanager
import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import time
from uuid import uuid4

from jsonschema import Draft202012Validator, FormatChecker
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import McpError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .adapters import MAX_OUTPUT_BYTES, MAX_PDF_RESULT_BYTES, read_secret, rest_call, stdio_call
from .audit import AuditLog
from .config import Principal, Settings, ToolConfig
from .remote import remote_call

DATE_FORMATS = FormatChecker(formats=["date"])
PAGE_SIZE = 50
MAX_BODY_BYTES = 1024 * 1024
MANAGEMENT_ROLES = {"administrator", "integration_manager", "auditor", "reader"}
AUDIT_ROLES = {"administrator", "auditor"}
CONSOLE = Path(__file__).with_name("console")
CONSOLE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}
PERMISSION_ERROR = "Tool unavailable"
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{32,128}")


class Coordinator:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.audit = AuditLog(settings.audit_db)
        self.tokens: dict[bytes, Principal] = {}
        for principal in settings.principals:
            token = read_secret(principal.token_file)
            digest = hashlib.sha256(token.encode()).digest()
            if not TOKEN_PATTERN.fullmatch(token) or digest in self.tokens:
                raise ValueError("caller credentials must be distinct high-entropy bearer tokens")
            self.tokens[digest] = principal
        self.tools = {(tool.tenant, tool.name): tool for tool in settings.tools}
        self.rest = {(item.tenant, item.id): item for item in settings.rest}
        self.remote = {(item.tenant, item.id): item for item in settings.remote}
        self.stdio = {(item.tenant, item.id): item for item in settings.stdio}
        self.semaphore = asyncio.Semaphore(settings.concurrent_calls)
        self.calls: dict[str, deque[float]] = defaultdict(deque)

    def authenticate(self, request: Request) -> Principal | None:
        headers = request.headers.getlist("authorization")
        if len(headers) != 1:
            return None
        scheme, _, token = headers[0].partition(" ")
        if scheme.lower() != "bearer" or not TOKEN_PATTERN.fullmatch(token):
            return None
        supplied = hashlib.sha256(token.encode()).digest()
        match = None
        for expected, principal in self.tokens.items():
            if hmac.compare_digest(expected, supplied):
                match = principal
        return match

    def visible(self, principal: Principal) -> list[ToolConfig]:
        return [
            self.tools[principal.tenant, name] for name in sorted(set(principal.tools))
            if self.tools[principal.tenant, name].enabled
        ]

    def accept_call(self, principal: Principal) -> bool:
        window = self.calls[principal.id]
        now = time.monotonic()
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= self.settings.calls_per_minute or self.semaphore.locked():
            return False
        window.append(now)
        return True

    async def invoke(self, principal: Principal, name: str, args: dict) -> types.CallToolResult:
        correlation_id = uuid4().hex
        started = time.monotonic()
        tool = self.tools.get((principal.tenant, name))
        allowed = tool is not None and tool.enabled and name in principal.tools
        integration = tool.integration if allowed else None
        audit_name = name if allowed else "[unavailable]"
        status = "denied"
        try:
            if not allowed:
                return call_error(PERMISSION_ERROR)
            if not self.accept_call(principal):
                status = "limited"
                return call_error("Call limit reached")
            if not Draft202012Validator(tool.input_schema, format_checker=DATE_FORMATS).is_valid(args):
                status = "invalid_input"
                return call_error("Arguments do not match tool schema")
            self.audit.record(correlation_id, principal, audit_name, integration, "started", 0)
            status = "interrupted"
            async with self.semaphore, asyncio.timeout(tool.timeout):
                if tool.kind == "local":
                    output = {"status": "ok"}
                elif tool.kind == "rest":
                    output = await rest_call(self.rest[tool.tenant, tool.integration], tool, args)
                elif tool.kind == "remote":
                    output = await remote_call(self.remote[tool.tenant, tool.integration], tool, args)
                else:
                    output = await stdio_call(self.stdio[tool.tenant, tool.integration], tool, args)
            encoded = json.dumps(output, allow_nan=False, ensure_ascii=False)
            limit = MAX_PDF_RESULT_BYTES if tool.response_format == "pdf" else MAX_OUTPUT_BYTES
            if len(encoded.encode()) > limit:
                status = "too_large"
                return call_error("Upstream result is too large")
            if not Draft202012Validator(tool.output_schema).is_valid(output):
                status = "invalid_output"
                return call_error("Upstream result did not match the reviewed schema")
            status = "ok"
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=encoded)],
                structuredContent=output,
            )
        except TimeoutError:
            status = "timeout"
            return call_error("Upstream timeout")
        except Exception:
            status = "error"
            return call_error("Upstream or coordinator error")
        finally:
            self.audit.record(
                correlation_id, principal, audit_name, integration, status,
                int((time.monotonic() - started) * 1000),
            )


def call_error(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=message)], isError=True)


def unauthorized() -> Response:
    return JSONResponse({"error": "authentication required"}, 401, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def create_app(settings: Settings | None = None) -> Starlette:
    if settings is None:
        config_path = Path(os.environ["MARVEEN_COORDINATOR_CONFIG"])
        settings = Settings.model_validate_json(config_path.read_bytes())
    coordinator = Coordinator(settings)
    server = Server("marveen-mcp-coordinator", version="0.1.0")

    @server.list_tools()
    async def list_tools(request: types.ListToolsRequest) -> types.ListToolsResult:
        principal = server.request_context.request.state.principal
        cursor = request.params.cursor if request and request.params else None
        tools = coordinator.visible(principal)
        if cursor is not None and (
            not re.fullmatch(r"[0-9]{1,8}", cursor)
            or int(cursor) < PAGE_SIZE or int(cursor) % PAGE_SIZE or int(cursor) >= len(tools)
        ):
            raise McpError(types.ErrorData(code=types.INVALID_PARAMS, message="Invalid tool cursor"))
        offset = int(cursor) if cursor is not None else 0
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=tool.name, description=tool.description,
                    inputSchema=tool.input_schema, outputSchema=tool.output_schema,
                    annotations=types.ToolAnnotations(readOnlyHint=True),
                )
                for tool in tools[offset:offset + PAGE_SIZE]
            ],
            nextCursor=str(offset + PAGE_SIZE) if offset + PAGE_SIZE < len(tools) else None,
        )

    async def call_tool(request: types.CallToolRequest) -> types.ServerResult:
        principal = server.request_context.request.state.principal
        result = await coordinator.invoke(principal, request.params.name, request.params.arguments or {})
        return types.ServerResult(result)

    server.request_handlers[types.CallToolRequest] = call_tool

    connector = StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=True,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(settings.allowed_hosts),
            allowed_origins=[],
        ),
    )

    @asynccontextmanager
    async def lifespan(app):
        async with connector.run():
            yield

    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    async def admin_console(request: Request) -> Response:
        return FileResponse(CONSOLE / "index.html", headers=CONSOLE_HEADERS)

    async def console_style(request: Request) -> Response:
        return FileResponse(CONSOLE / "console.css", media_type="text/css", headers=CONSOLE_HEADERS)

    async def console_script(request: Request) -> Response:
        return FileResponse(CONSOLE / "console.js", media_type="text/javascript", headers=CONSOLE_HEADERS)

    async def admin_catalog(request: Request) -> Response:
        principal = coordinator.authenticate(request)
        if principal is None:
            return unauthorized()
        if principal.role not in MANAGEMENT_ROLES:
            return JSONResponse({"error": "permission denied"}, 403, headers={"Cache-Control": "no-store"})
        tools = [
            tool.model_dump(exclude={"path", "query", "upstream_tool"})
            for tool in coordinator.tools.values() if tool.tenant == principal.tenant
        ]
        integration_names = {tool["integration"] for tool in tools}
        integration_names.update(
            item.id for item in settings.rest + settings.stdio + settings.remote if item.tenant == principal.tenant
        )
        return JSONResponse(
            {"tenant": principal.tenant, "integrations": sorted(integration_names), "tools": tools},
            headers={"Cache-Control": "no-store"},
        )

    async def admin_audit(request: Request) -> Response:
        principal = coordinator.authenticate(request)
        if principal is None:
            return unauthorized()
        if principal.role not in AUDIT_ROLES:
            return JSONResponse({"error": "permission denied"}, 403, headers={"Cache-Control": "no-store"})
        rows = await asyncio.to_thread(coordinator.audit.recent, principal.tenant)
        return JSONResponse({"events": rows}, headers={"Cache-Control": "no-store"})

    async def mcp_endpoint(scope, receive, send):
        request = Request(scope, receive)
        principal = coordinator.authenticate(request)
        if principal is None:
            await unauthorized()(scope, receive, send)
            return
        if request.method == "POST":
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    await JSONResponse({"error": "request too large"}, 413)(scope, receive, send)
                    return
                body.extend(chunk)

            async def replay():
                nonlocal body
                if body is None:
                    return await receive()
                result = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return result
        else:
            replay = receive
        request.state.principal = principal
        await connector.handle_request(scope, replay, send)

    class McpEndpoint:
        async def __call__(self, scope, receive, send):
            await mcp_endpoint(scope, receive, send)

    return Starlette(
        routes=[
            Route("/healthz", health),
            Route("/admin/", admin_console),
            Route("/admin/assets/console.css", console_style),
            Route("/admin/assets/console.js", console_script),
            Route("/admin/catalog", admin_catalog),
            Route("/admin/audit", admin_audit),
            Route("/mcp", McpEndpoint(), methods=["GET", "POST", "DELETE"]),
        ],
        lifespan=lifespan,
    )
