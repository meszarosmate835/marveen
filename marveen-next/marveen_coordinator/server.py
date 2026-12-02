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
from .billingo import registry_entries
from .billingo_vault import BillingoVault, EncryptedConnectionStore
from .config import Principal, Settings, ToolConfig
from .console_auth import ConsoleAuth, SESSION_COOKIE, SESSION_SECONDS
from .google_drive import drive_call, google_drive_tools, prepare_connection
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
    def __init__(self, settings: Settings, vault_key_file: Path | None = None):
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
        self.connections: dict[str, EncryptedConnectionStore] = {}
        self.dynamic_tools: dict[str, dict[str, dict[str, ToolConfig]]] = {}
        self.billingo_integrations = {}
        if vault_key_file:
            database = settings.audit_db.with_name("integration-vault.sqlite")
            self.connections = {
                "billingo": BillingoVault(database, vault_key_file),
                "google_drive": EncryptedConnectionStore(database, vault_key_file, "google_drive"),
            }
            for tenant in {principal.tenant for principal in settings.principals}:
                integration, proposals = registry_entries(tenant, None)
                self.billingo_integrations[tenant] = integration
                self.dynamic_tools[tenant] = {
                    "billingo": {tool.name: tool.model_copy(update={"enabled": True}) for tool in proposals},
                    "google_drive": google_drive_tools(tenant),
                }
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

    def vault_tools(self, tenant: str, *, identity: str | None = None) -> dict[str, ToolConfig]:
        tools = {}
        for integration, vault in self.connections.items():
            assigned = vault.principal(tenant)
            if assigned and (identity is None or assigned == identity):
                tools.update(self.dynamic_tools[tenant][integration])
        return tools

    def visible(self, principal: Principal) -> list[ToolConfig]:
        tools = self.vault_tools(principal.tenant, identity=principal.id)
        tools.update({
            name: self.tools[principal.tenant, name] for name in principal.tools
            if (principal.tenant, name) in self.tools and self.tools[principal.tenant, name].enabled
        })
        return [tools[name] for name in sorted(tools)]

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
        vault_tool = False
        prefix, _, _ = name.partition("__")
        if tool is None and prefix in self.connections:
            tool = self.dynamic_tools[principal.tenant][prefix].get(name)
            vault_tool = tool is not None
            allowed = vault_tool and self.connections[prefix].principal(principal.tenant) == principal.id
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
                elif vault_tool:
                    secret = self.connections[prefix].secret(principal.tenant, principal.id)
                    if secret is None:
                        status = "denied"
                        return call_error(PERMISSION_ERROR)
                    if prefix == "billingo":
                        output = await rest_call(self.billingo_integrations[principal.tenant], tool, args, secret=secret)
                    else:
                        output = await drive_call(tool, args, secret)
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


def create_app(
    settings: Settings | None = None, *,
    admin_tenant: str | None = None, vault_key_file: Path | None = None,
) -> Starlette:
    if settings is None:
        config_path = Path(os.environ["MARVEEN_COORDINATOR_CONFIG"])
        settings = Settings.model_validate_json(config_path.read_bytes())
    admin_tenant = admin_tenant or os.environ.get("MARVEEN_ADMIN_TENANT")
    if admin_tenant and admin_tenant not in {principal.tenant for principal in settings.principals}:
        raise ValueError("the console administrator tenant must exist in the coordinator registry")
    auth = ConsoleAuth(settings.audit_db.with_name("console-auth.sqlite"), admin_tenant) if admin_tenant else None
    attempts: deque[float] = deque()
    password_lock = asyncio.Lock()
    configured_vault_key = os.environ.get("MARVEEN_VAULT_KEY_FILE")
    if vault_key_file is None and configured_vault_key:
        vault_key_file = Path(configured_vault_key)
    coordinator = Coordinator(settings, vault_key_file)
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

    def dashboard_principal(request: Request):
        if request.headers.get("authorization"):
            return coordinator.authenticate(request)
        return auth.authenticate(request.cookies.get(SESSION_COOKIE, "")) if auth else None

    def auth_result(payload: dict, status: int = 200) -> JSONResponse:
        return JSONResponse(payload, status, headers={"Cache-Control": "no-store"})

    def same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        return origin == f"{request.url.scheme}://{request.headers.get('host')}" and bool(origin)

    async def admin_login(request: Request) -> Response:
        if request.method == "GET":
            return auth_result({"password_login": auth is not None})
        if auth is None:
            return auth_result({"error": "Password login is disabled."}, 404)
        if not same_origin(request) or request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            return auth_result({"error": "Invalid login origin or format."}, 403)
        if auth.credential() is None:
            return auth_result({"error": "Set the initial admin password on the coordinator host."}, 409)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 4096:
                return auth_result({"error": "Login request is too large."}, 413)
            body.extend(chunk)
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            return auth_result({"error": "Invalid login request."}, 400)
        if not isinstance(payload, dict) or not all(isinstance(payload.get(key), str) for key in ("username", "password")):
            return auth_result({"error": "Invalid login request."}, 400)
        now = time.monotonic()
        while attempts and now - attempts[0] >= 60:
            attempts.popleft()
        if len(attempts) >= 12 or password_lock.locked():
            return auth_result({"error": "Too many attempts. Try again shortly."}, 429)
        attempts.append(now)
        async with password_lock:
            token = await asyncio.to_thread(auth.login, payload["username"], payload["password"])
        if not token:
            return auth_result({"error": "Invalid username or password."}, 401)
        response = auth_result({"status": "ok"})
        response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, path="/admin/",
                            secure=request.url.scheme == "https", httponly=True, samesite="strict")
        return response

    async def admin_logout(request: Request) -> Response:
        if not same_origin(request):
            return auth_result({"error": "Invalid logout origin."}, 403)
        if auth:
            auth.logout(request.cookies.get(SESSION_COOKIE, ""))
        response = auth_result({"status": "ok"})
        response.delete_cookie(SESSION_COOKIE, path="/admin/", httponly=True, samesite="strict")
        return response

    async def manage_integration(request: Request) -> Response:
        principal = dashboard_principal(request)
        if principal is None:
            return unauthorized()
        if principal.role != "administrator":
            return auth_result({"error": "Administrator access is required."}, 403)
        integration = request.path_params["integration"]
        vault = coordinator.connections.get(integration)
        if vault is None:
            return auth_result({"error": "The integration vault is disabled."}, 404)
        tenant = principal.tenant
        agents = sorted(item.id for item in settings.principals if item.tenant == tenant and item.role == "agent")
        can_edit = request.url.hostname in {"localhost", "127.0.0.1", "::1"} or request.url.scheme == "https"
        if request.method != "GET" and (not can_edit or not same_origin(request)):
            return auth_result({"error": "Use the SSH tunnel to change integration credentials."}, 403)
        if request.method == "DELETE":
            vault.remove(tenant)
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                return auth_result({"error": "Invalid connection format."}, 400)
            if any(item.tenant == tenant and item.id == integration for item in settings.rest):
                return auth_result({"error": "This tenant already has a registry entry for this integration."}, 409)
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 16384:
                    return auth_result({"error": "Connection request is too large."}, 413)
                body.extend(chunk)
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict) or payload.get("principal") not in agents:
                    return auth_result({"error": "Select an agent from this tenant."}, 400)
                if integration == "billingo":
                    key = payload.get("api_key")
                    if not isinstance(key, str):
                        raise ValueError("Enter a Billingo API key.")
                    secret = key.strip()
                else:
                    credentials = payload.get("credentials")
                    folder = payload.get("folder")
                    if not isinstance(credentials, str) or not isinstance(folder, str):
                        raise ValueError("Enter the service account JSON key and folder ID.")
                    secret = prepare_connection(credentials, folder.strip())
                vault.save(tenant, payload["principal"], secret)
            except json.JSONDecodeError:
                return auth_result({"error": "Invalid connection format."}, 400)
            except (ValueError, UnicodeError) as error:
                message = str(error) if type(error) is ValueError else "Invalid connection data."
                return auth_result({"error": message}, 400)
        assigned = vault.principal(tenant)
        return auth_result({
            "configured": assigned is not None, "principal": assigned, "agents": agents, "can_edit": can_edit,
        })

    async def admin_catalog(request: Request) -> Response:
        principal = dashboard_principal(request)
        if principal is None:
            return unauthorized()
        if principal.role not in MANAGEMENT_ROLES:
            return JSONResponse({"error": "permission denied"}, 403, headers={"Cache-Control": "no-store"})
        tools = [
            tool.model_dump(exclude={"path", "query", "upstream_tool"})
            for tool in (*coordinator.tools.values(), *coordinator.vault_tools(principal.tenant).values())
            if tool.tenant == principal.tenant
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
        principal = dashboard_principal(request)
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
            Route("/admin/login", admin_login, methods=["GET", "POST"]),
            Route("/admin/logout", admin_logout, methods=["POST"]),
            Route("/admin/integrations/{integration}", manage_integration, methods=["GET", "POST", "DELETE"]),
            Route("/admin/catalog", admin_catalog),
            Route("/admin/audit", admin_audit),
            Route("/mcp", McpEndpoint(), methods=["GET", "POST", "DELETE"]),
        ],
        lifespan=lifespan,
    )
