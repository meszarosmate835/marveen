"""Owner-invoked export of issued Billingo invoices as Google Drive PDFs."""

import argparse
import asyncio
import base64
from contextlib import closing
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

import httpx

from .adapters import AdapterError, rest_call
from .billingo import registry_entries
from .billingo_vault import EncryptedConnectionStore
from .config import Settings
from .google_drive import DRIVE_URL, access_token

FOLDER_NAME = "dev-billingo"
FOLDER_TYPE = "application/vnd.google-apps.folder"
PDF_LIMIT = 5 * 1024 * 1024
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
METADATA_FIELDS = "id,name,mimeType,parents,trashed,driveId,md5Checksum,appProperties,capabilities(canAddChildren)"


class DriveWriter:
    def __init__(self, client: httpx.AsyncClient, connection: dict):
        self.client = client
        self.connection = connection
        self.token = ""

    async def request(self, method, url, *, headers=None, **kwargs):
        if not self.token:
            self.token = await access_token(self.client, self.connection, write=True)
        for attempt in range(2):
            response = await self.client.request(
                method, url, headers={**(headers or {}), "Authorization": f"Bearer {self.token}"}, **kwargs,
            )
            if response.status_code != 401 or attempt == 1:
                return response
            self.token = await access_token(self.client, self.connection, write=True)

    async def get_file(self, file_id):
        response = await self.request("GET", f"{DRIVE_URL}/{file_id}",
                                      params={"fields": METADATA_FIELDS, "supportsAllDrives": "true"})
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def verify_root(self, root):
        # Check the folder's ownership model before requesting write access or allocating files.
        token = await access_token(self.client, self.connection)
        response = await self.client.get(
            f"{DRIVE_URL}/{root}", params={"fields": METADATA_FIELDS, "supportsAllDrives": "true"},
            headers={"Authorization": f"Bearer {token}"},
        )
        response.raise_for_status()
        folder = response.json()
        if folder.get("mimeType") != FOLDER_TYPE or folder.get("trashed"):
            raise AdapterError("The configured Google Drive resource is not an active folder.")
        if not folder.get("driveId") and self.connection.get("mode") != "authorized_user":
            raise AdapterError("My Drive uploads require a Google user OAuth connection. A service account can upload to a shared drive.")
        writable = await self.get_file(root)
        if not writable or not writable.get("capabilities", {}).get("canAddChildren"):
            raise AdapterError("The Google identity must have permission to add files to the configured folder.")

    async def list_children(self, parent, extra_query=""):
        params = {
            "q": f"'{parent}' in parents and trashed = false{extra_query}",
            "fields": f"nextPageToken,files({METADATA_FIELDS})", "pageSize": 100,
            "supportsAllDrives": "true", "includeItemsFromAllDrives": "true",
        }
        seen_pages = set()
        results = []
        while True:
            response = await self.request("GET", DRIVE_URL, params=params)
            response.raise_for_status()
            payload = response.json()
            results.extend(item for item in payload.get("files", []) if parent in item.get("parents", []))
            page = payload.get("nextPageToken")
            if not page:
                return results
            if page in seen_pages:
                raise AdapterError("Google Drive repeated a page token.")
            seen_pages.add(page)
            params["pageToken"] = page

    async def generate_id(self):
        response = await self.request("GET", f"{DRIVE_URL}/generateIds", params={"count": 1})
        response.raise_for_status()
        return response.json()["ids"][0]

    async def create(self, metadata: dict, pdf: bytes | None = None):
        params = {"supportsAllDrives": "true", "fields": METADATA_FIELDS}
        if pdf is None:
            response = await self.request("POST", DRIVE_URL, params=params, json=metadata)
        else:
            body, content_type = multipart_pdf(metadata, pdf)
            response = await self.request("POST", UPLOAD_URL, params={**params, "uploadType": "multipart"},
                                          content=body, headers={"Content-Type": content_type})
        if response.status_code != 409:
            response.raise_for_status()
        # A conflicting retry may refer to a completed prior request. Read it back before accepting it.
        found = await self.get_file(metadata["id"])
        if found is None:
            raise AdapterError("Google did not confirm the requested file ID.")
        return found


def multipart_pdf(metadata: dict, pdf: bytes) -> tuple[bytes, str]:
    boundary = uuid4().hex
    marker = f"--{boundary}".encode()
    body = b"\r\n".join((
        marker, b"Content-Type: application/json; charset=UTF-8", b"", json.dumps(metadata).encode(),
        marker, b"Content-Type: application/pdf", b"", pdf, marker + b"--", b"",
    ))
    return body, f"multipart/related; boundary={boundary}"


class Journal:
    def __init__(self, path: Path):
        path.touch(mode=0o600, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS drive_export_id (
                    tenant TEXT NOT NULL, parent TEXT NOT NULL, object_key TEXT NOT NULL,
                    drive_id TEXT NOT NULL, PRIMARY KEY (tenant, parent, object_key)
                )
            """)

    async def reserve(self, writer: DriveWriter, tenant: str, parent: str, key: str) -> str:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT drive_id FROM drive_export_id WHERE tenant=? AND parent=? AND object_key=?",
                             (tenant, parent, key)).fetchone()
        if row:
            return row[0]
        drive_id = await writer.generate_id()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO drive_export_id VALUES (?, ?, ?, ?)", (tenant, parent, key, drive_id))
        return drive_id


async def get_destination(writer: DriveWriter, journal: Journal, tenant: str, root: str) -> str:
    matches = await writer.list_children(root, f" and name = '{FOLDER_NAME}'")
    if len(matches) > 1:
        raise AdapterError("Several dev-billingo items exist under the configured folder.")
    if matches:
        folder = matches[0]
    else:
        folder_id = await journal.reserve(writer, tenant, root, FOLDER_NAME)
        folder = await writer.create({"id": folder_id, "name": FOLDER_NAME, "mimeType": FOLDER_TYPE, "parents": [root]})
    if (folder.get("mimeType") != FOLDER_TYPE or root not in folder.get("parents", []) or folder.get("trashed")
            or folder.get("name") != FOLDER_NAME or not folder.get("capabilities", {}).get("canAddChildren")):
        raise AdapterError("The dev-billingo destination must be a writable child folder.")
    return folder["id"]


async def invoice_catalog(integration, list_tool, billing_key):
    invoices = {}
    page = 1
    expected_total = None
    while True:
        response = await rest_call(integration, list_tool, {"type": "invoice", "page": page, "per_page": 10},
                                   secret=billing_key)
        if page == 1:
            expected_total = response.get("total")
        if response.get("current_page", page) != page:
            raise AdapterError("Billingo returned an unexpected page.")
        records = response["data"]
        for invoice in records:
            identifier = invoice.get("id")
            if type(identifier) is not int or identifier <= 0 or identifier in invoices:
                raise AdapterError("Billingo returned a duplicate or invalid invoice ID.")
            invoices[identifier] = invoice
        last_page = response.get("last_page")
        if not records or (last_page is not None and page >= last_page):
            break
        if last_page is None and not response.get("next_page_url") and len(records) < 10:
            break
        page += 1
    if expected_total is not None and expected_total != len(invoices):
        raise AdapterError("Billingo document count changed during enumeration.")
    return invoices


async def download_invoice(integration, download_tool, billing_key, identifier: int):
    for attempt in range(3):
        result = await rest_call(integration, download_tool, {"id": identifier}, secret=billing_key, pdf_limit=PDF_LIMIT)
        if result["status"] == "ready":
            return base64.b64decode(result["base64"], validate=True)
        if attempt < 2:
            await asyncio.sleep(2**attempt)
    raise AdapterError("Billingo is still preparing an invoice PDF. Retry the export to resume.")


async def export_invoices(writer, journal, tenant, root, integration, tools, billing_key, invoices):
    if not invoices:
        return {"uploaded": 0, "already_verified": 0}
    destination = await get_destination(writer, journal, tenant, root)
    existing = {}
    for item in await writer.list_children(destination):
        properties = item.get("appProperties", {})
        if properties.get("marveenBillingoTenant") != tenant:
            continue
        identifier = properties.get("marveenBillingoId")
        if identifier in existing:
            raise AdapterError("Duplicate Billingo exports exist under dev-billingo.")
        if identifier:
            existing[identifier] = item
    uploaded = skipped = 0
    for identifier, invoice in invoices.items():
        key = str(identifier)
        pdf = await download_invoice(integration, tools["billingo__download_document"], billing_key, identifier)
        checksum = hashlib.md5(pdf, usedforsecurity=False).hexdigest()
        file = existing.get(key)
        if file is None:
            name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(invoice.get("invoice_number") or "invoice"))[:96].strip("._")
            drive_id = await journal.reserve(writer, tenant, destination, key)
            file = await writer.create({
                "id": drive_id, "name": f"{name or 'invoice'}--{key}.pdf", "mimeType": "application/pdf",
                "parents": [destination], "appProperties": {"marveenBillingoId": key, "marveenBillingoTenant": tenant},
            }, pdf)
            uploaded += 1
        else:
            skipped += 1
        if (file.get("md5Checksum") != checksum or file.get("mimeType") != "application/pdf"
                or destination not in file.get("parents", []) or file.get("trashed")
                or file.get("appProperties", {}).get("marveenBillingoId") != key
                or file.get("appProperties", {}).get("marveenBillingoTenant") != tenant):
            raise AdapterError("An existing export did not match the Billingo PDF.")
    return {"uploaded": uploaded, "already_verified": skipped, "destination_id": destination}


async def run(tenant: str, apply: bool):
    settings = Settings.model_validate_json(Path(os.environ["MARVEEN_COORDINATOR_CONFIG"]).read_bytes())
    directory = settings.audit_db.parent
    vault_key = Path(os.environ["MARVEEN_VAULT_KEY_FILE"])
    path = directory / "integration-vault.sqlite"
    billing = EncryptedConnectionStore(path, vault_key, "billingo")
    drive = EncryptedConnectionStore(path, vault_key, "google_drive")
    billing_key = billing.secret(tenant, billing.principal(tenant))
    drive_data = drive.secret(tenant, drive.principal(tenant))
    if not billing_key or not drive_data:
        raise AdapterError("Connect both Billingo and Google Drive for this tenant first.")
    drive_connection = json.loads(drive_data)
    integration, proposals = registry_entries(tenant, None)
    tools = {tool.name: tool for tool in proposals}
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=30) as client:
        writer = DriveWriter(client, drive_connection)
        root = drive_connection["folder"]
        await writer.verify_root(root)
        invoices = await invoice_catalog(integration, tools["billingo__list_documents"], billing_key)
        if not apply:
            return {"invoice_count": len(invoices), "destination": FOLDER_NAME, "drive_write_ready": True}
        lock_path = directory / "billingo-drive-export.lock"
        with lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return {"invoice_count": len(invoices), **await export_invoices(
                writer, Journal(directory / "billingo-drive-export.sqlite"), tenant, root, integration, tools,
                billing_key, invoices,
            )}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--apply", action="store_true", help="create the destination and upload the invoice PDFs")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = asyncio.run(run(args.tenant, args.apply))
    except AdapterError as error:
        parser.exit(1, f"Export stopped: {error}\n")
    except httpx.HTTPStatusError as error:
        parser.exit(1, f"Export stopped: upstream HTTP {error.response.status_code}. Retry to resume.\n")
    except (OSError, KeyError, ValueError, httpx.RequestError):
        parser.exit(1, "Export stopped: invalid configuration, interrupted request or export already running.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
