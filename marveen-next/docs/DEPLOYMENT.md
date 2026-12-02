# Deployment

Use the staging instructions in the [README](../README.md). Compose needs Docker and a non-root UID/GID matching the owner of the runtime directory. Override `MARVEEN_MCP_PORT` when running a second stack. Use a unique Compose project name and runtime directory for each staging deployment. The runtime directory contains the registry and credentials under `config/` and SQLite state under `data/`.

This Compose file deploys the independent coordinator. Hermes profiles can point to it via host loopback when Hermes runs on the same host. For access from an operator machine, tunnel the loopback port using SSH. A production stack, encrypted credential management and TLS ingress remain open.

The coordinator console is available at `/admin/` over the same loopback listener or tunnel. Use an operator token to view the tenant catalog and audit log.

## LAN dashboard

Set `MARVEEN_DASHBOARD_BIND_IP` to an address assigned to the host and optionally set `MARVEEN_DASHBOARD_PORT` in the Compose environment. Start the dashboard proxy with both Compose files:

```sh
docker compose -f docker-compose.yml -f docker-compose.lan.yml up --build -d
```

Open `/admin/` on the configured LAN address and port. The LAN listener serves the console and its read-only management API over HTTP. The coordinator's MCP port stays published on loopback.

## Administrator sign-in

Set `MARVEEN_ADMIN_TENANT` to an existing tenant ID in the Compose environment. The console displays username and password sign-in in this mode. Configure the initial `admin` password from the server with an interactive terminal:

```sh
docker compose exec mcp-coordinator python -m marveen_coordinator configure-admin
```

The initial current password is `admin`. Enter a new password of at least 12 characters and confirm it. The default password can be used only for this first local setup. After setup, sign in at `/admin/` as `admin` using the new password. Run the same command with the current password to change it later. A password change invalidates all existing browser sessions.

The account and sessions persist in `console-auth.sqlite` in the coordinator data directory. Existing programmatic bearer tokens continue to be scoped by the registry. The staging LAN listener uses HTTP. An SSH tunnel to the coordinator loopback port provides encrypted access from an operator machine.
