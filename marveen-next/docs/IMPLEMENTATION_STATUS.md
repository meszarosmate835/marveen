# Implementation status and backlog

| Milestone | Current evidence | Remaining acceptance |
|---|---|---|
| Discovery | Source-backed parity inventory and gateway ADR | Complete connector and route audit, approve data migration expectations |
| Hermes foundation | v0.22.2 source and installed host inspected, 12-role staging renderer and native Hermes MCP discovery on the target | Confirm live Codex and Mistral entitlement, run provider calls, isolate roles, exercise Kanban and gateway |
| MCP coordinator | Independent Streamable HTTP, scoped registry, REST and stdio, OpenAPI proposals, audit, protocol tests and successful Docker Compose build and smoke test on the target | Remote HTTP/SSE upstreams, catalog notifications, admin UI, persistent configuration, production deployment |
| Financial integrations | Disabled Billingo v3 JSON read proposals and fixture tests | Verify Billingo and NAV in test accounts, add NAV tooling, PDF retrieval, approval and reconciliation |
| Legacy migration | Initial parity mapping | Implement dry-run, incremental imports, historical search and rollback against fixtures |
| Autonomous development | Role definitions | Orchestrate code changes, testing and independent review in isolated development workspaces with scoped credentials |
| Hardening | Deny-by-default policy, resource limits, threat model, CI workflow and checked WAL backup | Production identity, audit retention, monitoring, recovery drills and end-to-end verification |
