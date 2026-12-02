# Marveen Next development

Make changes under this directory unless the task explicitly covers shared infrastructure such as CI. Keep upstream Hermes code version-pinned and prefer the supported CLI, configuration and MCP interfaces. Run the tests from this directory. Use fixture credentials and mock services in CI.

Treat the coordinator registry and stdio definitions as reviewed deployment configuration. Tests for adapters should cover cross-tenant access, denied writes, schema validation and sanitized errors. Production deployment, financial writes, credentials and provider spending require the applicable owner's approval. Keep evidence and gaps current in the implementation status and parity matrix.
