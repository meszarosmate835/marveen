# Implementation status and backlog

| Milestone | Current evidence | Remaining acceptance |
|---|---|---|
| Discovery | Source-backed parity inventory and gateway ADR | Complete connector and route audit, approve data migration expectations |
| Hermes foundation | v0.22.2 source and installed host inspected, 12-role staging renderer, native MCP discovery and authorized live Codex OAuth inference on the target | Configure a Mistral staging credential and validate entitlement and inference, isolate roles, exercise Kanban and gateway |
| MCP coordinator | Independent Streamable HTTP, scoped registry, REST, stdio and remote MCP transports, OpenAPI proposals, audit, responsive read-only console, protocol tests and Docker Compose smoke tests | Authorized remote upstream acceptance tests, catalog notifications, write-side administration and persistent configuration, production deployment |
| Financial integrations | Twelve Billingo v3.0.14 read tools, with standalone setup, disabled registry proposals and fixture tests | Verify Billingo and NAV in test accounts, add NAV tooling, approvals and reconciliation |
| Legacy migration | Initial parity mapping and fixture-tested historical archive with dry run, incremental import, search and rollback | Translate archived and file-based data into native Hermes records |
| Autonomous development | Native Kanban requirement graph with assigned roles, idempotent retry and verified dependency promotion | Dispatch real coding, testing and review jobs in isolated workspaces, handle corrective tasks and publish draft PRs |
| Hardening | Deny-by-default policy, resource limits, threat model, CI workflow and checked WAL backup | Production identity, audit retention, monitoring, recovery drills and end-to-end verification |
