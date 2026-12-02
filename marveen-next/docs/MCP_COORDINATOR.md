# MCP coordinator

Connect a client using Streamable HTTP at `/mcp` and its own bearer token. The SDK handles the MCP initialization and protocol version negotiation. Tools use a stable integration prefix, such as `core__status`. A tool belongs to one tenant in the registry and needs an explicit scope grant. Tool listing pages contain up to 50 entries. The HTTP management endpoints are currently tenant-scoped reads.

| Endpoint | Access |
|---|---|
| `GET /healthz` | Liveness |
| `/mcp` | Authenticated callers with explicit tool scopes |
| `GET /admin/` | Read-only console. Supply a management token to load data. |
| `GET /admin/catalog` | Administrator, integration manager, auditor, reader |
| `GET /admin/audit` | Administrator, auditor |

The static registry defines enabled tools, principal scopes and reviewed upstream connection settings. Token or registry changes take effect after a coordinator restart. Reviewed upstream aliases support stdio, remote Streamable HTTP and legacy SSE. Resource and prompt forwarding, automatic alias registration, change notifications and live registry edits remain open.

The console shows registered integrations, enabled tools, input and output schemas and recent tenant audit events when the role permits them. The browser keeps the entered token only for the current page connection. The API remains authoritative for permissions. Configure integrations and rotate tokens through the deployment registry.
