# 0001. Coordinator protocol foundation

Use the maintained official MCP Python SDK for the protocol boundary.
Keep the coordinator independent of Hermes and use the SDK client in protocol tests.

ContextForge provides discovery, federation, virtual servers, access control and an admin UI. It is the strongest candidate for replacing a future registry layer if an evaluation can prove exact-call approval binding and tenant-specific credentials across adapters. FastMCP offers convenient proxy transports and composition. Neither product's documentation alone verifies the project's financial reconciliation and approval requirements.

Start with a small, read-only coordinator around the official SDK. The reviewed tool catalog and policy decision stay in the coordinator regardless of the eventual upstream registry. Re-evaluate the gateway decision before adding production dynamic registrations, high availability or remote upstreams.

- [ContextForge gateway and virtual servers](https://ibm.github.io/mcp-context-forge/latest/using/servers/)
- [FastMCP proxy servers](https://gofastmcp.com/servers/proxy)
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
