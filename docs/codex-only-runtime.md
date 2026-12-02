# Codex-only runtime (proposal)

Status: draft design; NOT a supported deployment mode yet.

## Goal
Run Marveen main agent, workers and scheduled inference without Claude Code, Anthropic credentials or implicit Claude fallback. Preserve existing mixed/Claude deployments by default. First target Linux/Docker, web dashboard and Telegram; other channels and OS installers follow before claiming full parity.

## Existing building blocks
- src/web/agent-engine.ts: Codex config, identity, relay sandbox; currently rejects channel ownership and remote/runAsUser.
- scripts/codex-agent.sh: interactive launcher and version checks.
- src/web/agent-process.ts: local Codex launch and relay lifecycle.
- src/web/codex-transcript-root.ts and schedule-runner.ts: rollout evidence, not a complete conversation adapter.
- src/channel-coordinator.ts: Telegram backup poller; can be evolved into exclusive primary ingress.
- scripts/channels.sh and agent-worker.ts: Claude-specific main and internal worker lifecycle.

## Proposed contract
Opt-in MARVEEN_RUNTIME=codex-only; unset preserves current behavior. Reject unknown runtime values, explicit Claude agents, malformed configuration and unsupported execution paths before starting inference. Do not silently downgrade to Claude. Use separate CODEX_HOME per agent initially, or existing identity overrides with explicit isolation. Do not share an agent's credential-bearing config with its workspace. Support user-provisioned Codex login and API credentials through supported Codex mechanisms; never copy tokens into prompts or log them.

## Delivery sequence
1. Runtime policy: central resolver and tests, then wire every launch/restart/recovery/SDK path, including scripts and scheduler. Until all are wired, do not expose an operational codex-only switch.
2. Runtime lifecycle: introduce engine adapter for start, send, interrupt, resume, stop, health and structured events; first reuse existing Codex launcher, evaluate app-server for structured sessions. Persist agent/thread association and reconcile on restart, never resume an unrelated shared-seat session.
3. Main agent: decouple main identity from Claude channels tmux service; preserve existing message IDs, DB, memory, Kanban and scheduler. Convert internal fast/slow workers too. Model IDs and effort settings must be engine-specific.
4. Gateway: make Telegram coordinator explicitly own polling in Codex mode; disable native poller, persist offsets after durable enqueue, deduplicate update IDs, preserve sender authorization and reply destination. Implement outbound reply through authenticated Marveen API/relay; add Discord, Slack and Teams separately.
5. Security: inventory Claude hooks (destructive commands, email approval, DB writes, credentials, sender role, egress). Enforce equivalent policies at broker/OS/MCP boundaries rather than relying on prompt instructions. Keep relay default and fail closed for unported capabilities. Do not remove channel/remote/package restrictions until replacement controls are tested. Preserve transcript allowlist and redact secrets.
6. State: normalize Codex events for transcript and usage, distinguish accepted/started/completed/failed, persist delivery idempotency, handle crash between execution and acknowledgement. Retain old Claude transcripts as read-only history; no claim of native session conversion.
7. Deployment: Linux installer and Docker target must install pinned Codex only, skip Claude SDK/CLI setup, credentials, hooks, plugins and health probes. Audit static SDK imports and npm dependencies; keep legacy distribution working. Onboarding, dashboard and docs must accurately show unavailable capabilities.
8. Rollout: back up state, stop all old pollers/workers, migrate per-agent configs explicitly, validate login and relay, start new runtime. Rollback restores previous config and services without replaying acknowledged messages.

## Acceptance gates (all required for standalone Linux/Docker release)
- Clean host/container without Claude binary or Anthropic credentials boots and responds in web and Telegram.
- Main, internal workers, fleet agent, scheduled tasks and restart/recovery paths use Codex; instrument process launches to prove no Claude invocation.
- Existing mixed mode regression suite passes; invalid config fails closed.
- Unauthorized sender, email without approval, destructive write, secret read, cross-agent access and relay outage are denied.
- One Telegram poller per token; duplicate update/restart produces no duplicate side effects.
- Session resume stays scoped to agent; transcript authorization and redaction remain effective.
- Fresh install, upgrade, rollback and health checks pass; document unsupported features, quotas and auth setup.

## Test plan
Add unit tests for runtime policy and config, fake Codex executable integration tests for lifecycle and crash recovery, gateway fixtures for duplicate/unauthorized messages, relay negative tests, and clean Docker smoke tests. Run npm run typecheck, targeted Vitest tests, full npm test and Docker smoke on the repository's pinned Node version. A real authenticated Codex smoke run is separate from mocked CI. Do not merge as a completed feature until acceptance gates pass.

## Implementation progress (draft)
The first implementation slice adds the shared runtime engine policy, strict launch-time config parsing (no silent Claude launch on malformed JSON), and allowlisted Codex transcript display with workspace ownership checks, bounded reads and existing redaction. The standalone runtime flag is still reserved, not wired to application startup. Main agent, internal workers, channels, installer and security parity remain blockers. Unit tests are included but not executed in this environment.
