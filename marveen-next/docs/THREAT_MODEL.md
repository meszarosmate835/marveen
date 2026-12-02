# Threat model

| Threat | Staging control | Remaining work |
|---|---|---|
| Tenant hopping or tool enumeration | Tenant comes from bearer identity. A call requires an explicit grant and returns a generic denial. | Exercise credential rotation and revocation without a restart. |
| SSRF or upstream credential disclosure | Exact HTTPS origin, validated public address, fixed SNI, no redirects and separate upstream credential. Remote MCP requires all HTTP messages to use the registered origin. | Add enforceable egress filtering and test integration-specific destinations. |
| Malicious upstream documents | Return schema-checked data under output limits. Authorization remains server-side. | Add consumer-side injection simulations and isolate upstream processes. |
| Financial replay and ambiguous writes | Registry rejects L2 through L4. REST sends GET only. | Implement exact-call approvals, durable operation IDs and reconciliation before enabling writes. |
| Audit growth and resource exhaustion | Bounded requests, REST streaming cap, timeouts, per-principal rate limits, container limits. | Add transport rate limits, retention and monitoring. The SDK parses a stdio message before the coordinator checks its returned size. |
| Profile escape | Narrow staging tool selections. | Enforce per-agent OS or container boundaries, egress and spend limits before autonomous jobs. |
