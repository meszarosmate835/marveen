# Billingo MCP

The adapter implements twelve reviewed read operations from the Billingo v3.0.14 OpenAPI contract. It calls `https://api.billingo.hu/v3` using the `X-API-KEY` header.

| Area | Operations |
|---|---|
| Documents | List and filter, retrieve by ID, retrieve payment history, retrieve NAV status, download a PDF |
| Partners | List or search, retrieve by ID |
| Products | List or search, retrieve by ID |
| Document blocks | List or filter by type |
| Bank accounts | List, retrieve by ID |

Use `page` and `per_page` to navigate listings. The response includes Billingo's pagination metadata when present. Payment history appears under `items`. A successful PDF response contains `status: ready`, `mime_type` and `base64`. A Billingo `202` response yields `status: pending` so clients can decide whether to retry. PDF responses are capped at 1 MiB before encoding. The adapter exposes no write tools.

## Start a standalone instance

Create an instance with a test-account Billingo v3 read key in a private file. Create the parent runtime directory first. The command creates a new local directory and generates a separate MCP client token in `client.token`.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
mkdir -p .runtime
.venv/bin/python -m marveen_coordinator init-billingo .runtime/billingo \
  --tenant company_a --secret-file /absolute/path/to/billingo-v3.token
MARVEEN_COORDINATOR_CONFIG="$PWD/.runtime/billingo/registry.json" \
  .venv/bin/python -m uvicorn marveen_coordinator.server:create_app --factory \
  --host 127.0.0.1 --port 8766 --no-proxy-headers
```

Connect an MCP client using Streamable HTTP at `http://127.0.0.1:8766/mcp`. Read the generated `client.token` into the client's secret store and send it as a bearer token. Use a separate instance or tenant integration and separate credentials for each company.

## Add tools to an existing Marveen coordinator

```sh
python -m marveen_coordinator propose-billingo --tenant company_a \
  --secret-file /config/company-a-billingo.token
```

Merge the generated `rest` and `tools` entries into the deployment registry. All proposals start disabled. Enable the reviewed tools and grant their names to the selected tenant principals. Reload the coordinator after updating the registry.

The test suite uses fixture API responses, including an array for payment history, PDF download, the pending response, an oversized response and a rejected write tool. Live Billingo account acceptance is pending.

- [Billingo v3.0.14 OpenAPI documentation](https://app.swaggerhub.com/apis/Billingo/Billingo/3.0.14)
- [Machine-readable OpenAPI contract](https://api.swaggerhub.com/apis/Billingo/Billingo/3.0.14)

## Connect Billingo from the Coordinator dashboard

The existing staging dashboard uses the `staging` tenant. The administrator opens the console through an SSH tunnel to enter the key:

```sh
ssh -N -L 18766:127.0.0.1:18765 mate@192.168.78.249
```

Open `http://127.0.0.1:18766/admin/`, sign in as `admin`, and find **Billingo MCP**. Select the Hermes identity `developer`, enter the Billingo v3 test-account key, and select **Save connection**. Saving adds the twelve read tools to that identity's existing MCP catalog. No per-tool setup or service restart is needed. A Hermes session that already loaded its catalog can refresh it with `/reload mcp`. The catalog also loads when a new session starts.

For the staged Hermes profile `marveen-billingo`, check discovery from the server with `hermes -p marveen-billingo mcp test marveen`. The profile uses the coordinator's scoped MCP client token. The Billingo key is only used by the coordinator. Save a replacement key to rotate it, or remove the connection to withdraw the grant.

The database stores the Billingo key as authenticated ciphertext. `MARVEEN_VAULT_KEY_FILE` points to the master key on a read-only mount outside the database. Keep that key restricted and backed up separately from the encrypted database. The dashboard never reads the original API key back to the browser. The plain HTTP LAN proxy serves connection status and leaves credential editing to the tunneled dashboard.
