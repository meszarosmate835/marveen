# Architecture

Hermes owns the model authentication lifecycle, profiles, native agent runtime, and its Kanban, schedule, memory and gateway primitives. Marveen Next prepares profile defaults and uses one MCP endpoint for reviewed integrations. The coordinator is client-neutral and currently runs as one Python worker.

| Component | Pin | State |
|---|---|---|
| Hermes Agent | v0.22.2, `d923a5eb487a17c0a68801bba9ef0f56c81040a8` | On target host |
| MCP Python SDK | 1.30.0 | Client and server protocol tested |
| Coordinator container | Python 3.12.13, image digest in Dockerfile | Development Compose |
| Audit and configuration | SQLite WAL, reviewed JSON | Single-instance staging |

The service authenticates each HTTP MCP request, derives the tenant from the bearer token and authorizes tool discovery and invocation against the same registry. REST and stdio adapters use separate integration identities and credential files. The audit log records metadata and leaves tool inputs and outputs out of storage.

See the [gateway decision](adr/0001-mcp-foundation.md).

The development-board command queues a six-card dependency graph through the native Hermes Kanban CLI. Its final pull request handoff remains unassigned for an operator. See [development workflows](DEVELOPMENT_WORKFLOW.md).
