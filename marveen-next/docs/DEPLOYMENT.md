# Deployment

Use the staging instructions in the [README](../README.md). Compose needs Docker and a non-root UID/GID matching the owner of the runtime directory. Override `MARVEEN_MCP_PORT` when running a second stack. Use a unique Compose project name and runtime directory for each staging deployment. The runtime directory contains the registry and credentials under `config/` and SQLite state under `data/`.

This Compose file deploys the independent coordinator. Hermes profiles can point to it via host loopback when Hermes runs on the same host. For access from an operator machine, tunnel the loopback port using SSH. A production stack, encrypted credential management and TLS ingress remain open.

The coordinator console is available at `/admin/` over the same loopback listener or tunnel. Use an operator token to view the tenant catalog and audit log.
