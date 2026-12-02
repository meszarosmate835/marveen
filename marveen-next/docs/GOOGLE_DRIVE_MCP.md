# Google Drive through Marveen

A dedicated Google Cloud service account can read files in one explicitly selected Drive folder. The coordinator offers three read tools to the selected Hermes MCP identity. It lists direct children, reads metadata and extracts Google Docs or UTF-8 text up to 48 KiB. File IDs outside the selected folder and shortcut targets are denied. Share the folder with Viewer permission.

1. In a Google Cloud project, enable the Google Drive API. Create a dedicated service account and generate a JSON credential if organization policy permits it.
2. Share the Drive folder with the service account email as **Viewer**. Copy the folder ID from the Drive URL.
3. Start the encrypted tunnel with `ssh -N -L 18766:127.0.0.1:18765 mate@192.168.78.249`. Open the Coordinator at `http://127.0.0.1:18766/admin/` and sign in as admin.
4. In **Google Drive**, choose a Hermes identity, enter the folder ID and upload the JSON credential. Select **Save connection**. New Hermes sessions discover the tools through the existing Coordinator endpoint. An open session can use `/reload mcp`.

In staging, choose `marketing` to grant the tools to `marveen-marketing`. The financial role keeps its own MCP identity. The encrypted vault stores the Drive private key, the service account email and the folder ID. The dashboard returns connection status and identity, and the Coordinator obtains short-lived Google tokens using the read-only Drive scope. Agents receive neither the account key nor the Google access token.

- [Google service account authentication](https://developers.google.com/identity/protocols/oauth2/service-account)
- [Google Drive file listing](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list)
