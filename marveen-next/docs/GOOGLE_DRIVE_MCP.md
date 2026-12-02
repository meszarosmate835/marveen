# Google Drive through Marveen

A dedicated Google Cloud service account can read files in one explicitly selected Drive folder. The coordinator offers three read tools to the selected Hermes MCP identity. It lists direct children, reads metadata and extracts Google Docs or UTF-8 text up to 48 KiB. File IDs outside the selected folder and shortcut targets are denied. Share the folder with Viewer permission.

1. In a Google Cloud project, enable the Google Drive API. Create a dedicated service account and generate a JSON credential if organization policy permits it.
2. Share the Drive folder with the service account email as **Viewer**. Copy the folder ID from the Drive URL.
3. Start the encrypted tunnel with `ssh -N -L 18766:127.0.0.1:18765 mate@192.168.78.249`. Open the Coordinator at `http://127.0.0.1:18766/admin/` and sign in as admin.
4. In **Google Drive**, choose a Hermes identity, enter the folder ID and upload the JSON credential. Select **Save connection**. New Hermes sessions discover the tools through the existing Coordinator endpoint. An open session can use `/reload mcp`.

In staging, choose `marketing` to grant the tools to `marveen-marketing`. The financial role keeps its own MCP identity. The encrypted vault stores the Drive private key, the service account email and the folder ID. The dashboard returns connection status and identity, and the Coordinator obtains short-lived Google tokens using the read-only Drive scope. Agents receive neither the account key nor the Google access token.

- [Google service account authentication](https://developers.google.com/identity/protocols/oauth2/service-account)
- [Google Drive file listing](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list)

## Export Billingo invoice PDFs to dev-billingo

The export reads all Billingo invoice pages and uploads the PDFs into a `dev-billingo` child of the configured Drive folder. The operator invokes the batch from the coordinator container. API secrets come from the encrypted tenant vault, and PDF content flows through the coordinator without going to an AI model.

A service account can upload to a shared drive when it can add files there. A folder in My Drive requires a Google user OAuth authorization. For My Drive:

1. In Google Auth Platform, create a **Desktop app** OAuth client and download its JSON definition. If the consent screen is in testing mode, add your account to the test users.
2. On the local computer with your browser, run `python3 deployment/authorize-drive.py ~/Downloads/desktop-client.json ~/Downloads/marveen-drive-oauth.json`. Sign in as a Google user who can add files to the configured Drive folder and grant consent.
3. In the tunneled Coordinator dashboard, keep the target folder ID, choose the intended Hermes identity and upload `marveen-drive-oauth.json` in the Google Drive section. This replaces the tenant's Drive credential with the encrypted user grant.

On the coordinator server, verify access and count the invoice list before applying:

```sh
docker-compose -p marveen-next-staging exec -T mcp-coordinator \
  python -m marveen_coordinator.billingo_drive_export --tenant staging
docker-compose -p marveen-next-staging exec -T mcp-coordinator \
  python -m marveen_coordinator.billingo_drive_export --tenant staging --apply
```

The PDF limit is 5 MiB per file. The export validates parent folders and PDF checksums. Its SQLite journal preserves Google file IDs before attempting writes. A retry can verify completed PDFs without creating duplicate exports. Keep the staging data directory and journal between attempts.

- [Google desktop OAuth flow](https://developers.google.com/identity/protocols/oauth2/native-app)
- [Google Drive ownership and shared drives](https://developers.google.com/workspace/drive/api/guides/about-shareddrives)
- [Google Drive media uploads](https://developers.google.com/workspace/drive/api/guides/manage-uploads)

### Run the authorization from a headless Hermes VM

Copy the downloaded Google **Desktop app** client JSON to a private file on the VM. From the computer with your browser, open a terminal and start authorization with a forwarded callback port:

```sh
ssh -t -o ExitOnForwardFailure=yes -L 18767:127.0.0.1:18767 mate@192.168.78.249 \
  'cd ~/.local/share/marveen-next-staging && python3 deployment/authorize-drive.py --headless --callback-port 18767 ~/desktop-client.json ~/marveen-drive-oauth.json'
```

Open the printed link on the computer that started SSH. Keep the terminal open until authorization completes. The loopback OAuth callback traverses SSH and the generated JSON remains on the VM. Copy it to your computer over SCP and upload it in the tunneled Coordinator dashboard:

```sh
scp mate@192.168.78.249:marveen-drive-oauth.json .
```
