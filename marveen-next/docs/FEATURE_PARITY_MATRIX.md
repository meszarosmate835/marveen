# Marveen feature parity

Source baseline: Marveen `develop` at `c825678b2d12506c0ccc34e255297df8c44c984b`.
Hermes reference: `v0.22.2` at `d923a5eb487a17c0a68801bba9ef0f56c81040a8`.
These classifications describe the migration strategy. Each acceptance test must pass before its row is considered migrated.

| Marveen capability | Source evidence | Classification | Hermes mapping and acceptance gap |
|---|---|---|---|
| Agent identities, configuration and personas | `src/web/agent-config.ts`, `src/web/profiles.ts`, `templates/SOUL.md.template` | ADAPT | Profiles and SOUL.md. Preserve IDs and config mappings, validate separate credentials, disk state and workspaces. |
| CLAUDE.md and managed hooks | `templates/CLAUDE.md.template`, `scripts/hooks/` | ADAPT | Hermes reads project context. Convert supported instructions to AGENTS.md and map operational hooks separately. |
| Skills, factory, seed distribution and quarantine | `src/skill-cli-core.ts`, `src/web/skill-quarantine.ts`, `seed-skills/` | ADAPT | Native skills and plugins. Preserve approvals, provenance and seed update semantics. |
| Tiered memory, hybrid search, decay, Dream Engine and shared graph | `src/memory.ts`, `docs/memory-system.md`, `scheduled-tasks/dream-engine/` | PORT | Hermes profile memory and provider plugins cover primitives. Preserve full historical store and document search/retention differences. |
| Session transcripts and recovery | `src/web/agent-transcript.ts`, `docs/conversation-continuity.md` | ADAPT | Hermes session state and search. Archive legacy sessions until a lossless conversion is proven. |
| Durable inter-agent messaging, delegation and backpressure | `src/web/message-router.ts`, `docs/inter-agent-send-reliability.md` | ADAPT | Hermes Kanban handles task handoffs. Preserve independent inbox, delivery state and retry semantics. |
| Kanban tasks and dependencies | `src/web/routes/kanban.ts`, `src/kanban-dispatch.ts` | ADAPT | Native Hermes Kanban. Map IDs, status, dependencies, comments and archives. |
| Kanban views, projects, aging and WIP limits | `src/web/routes/kanban-projects.ts`, `docs/kanban.md` | PORT | Compare native board views and reconstruct missing behaviors. |
| Schedules and tasks | `src/web/schedule-registry.ts`, `src/web/schedule-runner.ts`, `scheduled-tasks/` | ADAPT | Hermes cron and delivery targets. Verify timezone, pause state, history and duplicate handling. |
| Heartbeats, alerts and watchdogs | `src/heartbeat.ts`, `HEARTBEAT.md`, `scripts/watchdog.sh` | ADAPT | Hermes cron plus host supervision. Verify quiet periods, routing and restart recovery. |
| Telegram, Slack and Discord | `src/channel-coordinator/`, `docs/channels.md` | NATIVE | Hermes gateway adapters. Verify pairing, per-profile routing, threads, progress and replay behavior. |
| Teams, WhatsApp and email-related workflows | `src/teams-send.ts`, `src/web/routes/connectors.ts`, `scripts/graph-mail.ts` | ADAPT | Hermes adapters and approved MCP integrations. Audit each channel's legacy authorization. |
| Voice transcription, replies and review | `scripts/voice/`, `src/web/voice-style.ts`, `src/web/video-review.ts` | ADAPT | Hermes voice transcriptions and replies. Verify hungarian audio, voice settings and review workflow separately. |
| Autonomy levels and owner alerts | `src/web/autonomy-level.ts`, `docs/heartbeat-autonomy.md` | PORT | Translate levels to centrally enforced policies. Verify each permitted and denied operation. |
| Approval workflows and channels | `src/approval-envelope.ts`, `src/web/routes/approvals.ts` | PORT | Preserve approvals as records. Bind new decisions to caller, operation, arguments and expiry. |
| Security gates, sandbox, board roles, credential vault | `scripts/hooks/`, `src/web/vault.ts`, `src/web/routes/security.ts` | REIMPLEMENT | Container trust boundary, scoped credentials, server-side policy. Prove equivalent protections by capability. |
| Fleet federation and service transfer | `src/web/federation/`, `src/web/fleet-transfer.ts` | PORT | Hermes profiles and Kanban are local primitives. Preserve peer/trust configuration and explicitly authorize transfers. |
| CostOps, quota events, budgets and usage | `src/costops/`, `src/web/agent-budget-alerts.ts` | ADAPT | Use Hermes usage telemetry where available. Port hard budget enforcement and missing quota states. |
| Provider selection and fallback | `src/web/model-fallback-store.ts`, `src/web/custom-providers.ts` | ADAPT | Native Codex and Mistral plus Hermes fallbacks. Enforce data handling before any cross-provider fallback. |
| Claude Code launch, Anthropic plan rotation and tmux pane recovery | `src/claude-plan-rotation.ts`, `src/web/agent-process.ts` | DEPRECATED | Hermes replaces the Claude-dependent execution and authentication lifecycle. Retain recovery and quota alert requirements. |
| Agent packages and marketplace | `src/web/agent-package/`, `src/web/gromzo-marketplace.ts` | PORT | Preserve package contents and import history. Revalidate third-party manifests and privileges. |
| MCP catalog, inherited config and connectors | `mcp-catalog.json`, `src/web/mcp-inheritance.ts`, `src/web/routes/connectors.ts` | REIMPLEMENT | Hermes MCP client plus central scoped catalog. Inventory connector-specific auth and workflows before import. |
| Billingo, Google, Graph and ancillary scripts | `scripts/billingo/`, `scripts/graph-*.ts`, `scripts/gdocs.py` | ADAPT | Central scoped read adapters first. Preserve tenant setup, mapping and recoverable writes. |
| Dashboard, operator/colleague roles and companion | `web/`, `src/web/routes/{operator,colleague,companion,overview}.ts` | ADAPT | Hermes dashboard for runtime. Preserve alternate operator views and add independent coordinator administration. |
| Monitoring and audit | `scripts/uptime-monitor.py`, `src/web/routes/{audit-log,spans,status,tool-log}.ts` | ADAPT | Use native runtime telemetry and coordinator audit. Verify access, retention and monitoring coverage. |
| Backup, migration and installers | `scripts/{backup,migrate}.sh`, `docs/MIGRATION.md`, `docker/` | PORT | Keep backup formats and restores documented. Exercise backups and migrations in isolation. |
| PR ledger, review gates and deployment safeguards | `scripts/{pr-ledger-collect.mjs,pre-pr-review.sh}`, `scripts/git-hooks/` | PORT | Preserve mandatory review as repository policy and keep production approval outside the development fleet. |
| Support access and bridge enrollment | `src/support-access-* `, `src/web/bridge-enroll.ts` | BLOCKED | No target mapping until the owner establishes a support-access trust policy. |
| Notes, ideas, research and intake | `src/web/routes/{notes,ideas,research}.ts`, `plugins/worksource/` | PORT | Use skills and Kanban for ingestion, preserve historical records and source-specific views. |
| CRM | `docs/crm/` | BLOCKED | Review the separate CRM repository and integration contract if parity includes that product. |

This is the initial source-backed inventory. Route-by-route behavior, connector-by-connector permissions and legacy production data require confirmation before declaring parity.
