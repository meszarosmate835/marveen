# Security model

- Principal tokens are generated with 32 bytes of randomness. Keep the token files outside source control and use trusted local mounts. The service stores token digests in memory.
- A principal's registry entry controls its tenant, management role and permitted tools. Every operation must have an explicit grant. The coordinator currently registers only L0 and L1 operations.
- REST traffic uses a fixed HTTPS hostname per tenant integration. The adapter verifies the resolved addresses, connects to a validated public IP with the original TLS SNI and Host, disables redirects and forwards only designated upstream credentials.
- Host administrators and reviewed stdio binaries are trusted within the staging process boundary. A stdio integration has the process's OS privileges. Add per-integration OS or container isolation before running third-party binaries with unrelated tenant credentials.
- The Compose port binds to IPv4 loopback. Keep the coordinator on loopback or configure an authenticated TLS termination point with a reviewed Host allowlist. Bearer scope, rate limits and approval must remain server-enforced.
