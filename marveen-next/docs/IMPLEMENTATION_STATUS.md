# Implementation status and backlog

| Milestone | Current evidence | Remaining acceptance |
|---|---|---|
| Discovery | Source-backed parity inventory and gateway ADR | Complete connector and route audit, approve data migration expectations |
| Hermes foundation | v0.22.2 source and installed host inspected, 12-role staging renderer | Confirm live Codex and Mistral entitlement, run provider calls, isolate roles, exercise Kanban and gateway |
| MCP coordinator | Independent Streamable HTTP, scoped registry, REST and stdio, OpenAPI proposals, audit and unit and protocol tests | Remote HTTP/SSE upstreams, catalog notifications, admin UI, persistent configuration, production deployment |
| Financial integrations | Read-only registry validation | Verify Billingo and NAV in test accounts, add company-specific templates, approval and reconciliation |
| Legacy migration | Initial parity mapping | Implement dry-run, incremental imports, historical search and rollback against fixtures |
| Autonomous development | Role definitions | Orchestrate code changes, testing and independent review in isolated development workspaces with scoped credentials |
| Hardening | Deny-by-default policy, resource limits, threat model | Production identity, audit retention, monitoring, recovery drills and end-to-end verification |
