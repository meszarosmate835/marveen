# Marveen Next

Marveen Next uses Hermes Agent for the agent runtime and a standalone MCP service for reviewed integrations. The current development milestone provides the read-only coordinator and staged Hermes profile configuration. See the [implementation status](docs/IMPLEMENTATION_STATUS.md) and [feature parity matrix](docs/FEATURE_PARITY_MATRIX.md) for acceptance gaps.

## Test locally

Python 3.11 or 3.12:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m pytest -q
```

## Run the staging coordinator

Run as a non-root host user. The example registry creates two fresh bearer tokens and contains a single local status tool.

```sh
python3 deployment/init-staging.py .runtime --container
MARVEEN_UID=$(id -u) MARVEEN_GID=$(id -g) docker compose up --build -d
curl -fsS http://127.0.0.1:8765/healthz
```

The MCP URL is `http://127.0.0.1:8765/mcp`. Read the agent token from `.runtime/config/developer.token` into the client's secret store. Use the operator token for `/admin/catalog` and `/admin/audit`. See [deployment](docs/DEPLOYMENT.md) and [provider setup](docs/PROVIDER_ROUTING.md).

Run Billingo separately or register its tools with the coordinator using the [Billingo MCP guide](docs/BILLINGO_MCP.md).
