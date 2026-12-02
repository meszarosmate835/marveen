import asyncio
import base64
import hashlib

import httpx
import pytest

from marveen_coordinator import billingo_drive_export as export, google_drive
from marveen_coordinator.adapters import AdapterError
from marveen_coordinator.billingo import registry_entries


def test_catalog_follows_each_page_and_rejects_repeated_ids(monkeypatch):
    integration, tools = registry_entries("staging", None)
    pages = {
        1: {"total": 2, "current_page": 1, "last_page": 2, "data": [{"id": 41}]},
        2: {"total": 2, "current_page": 2, "last_page": 2, "data": [{"id": 42}]},
    }

    async def billing(_integration, _tool, args, *, secret):
        assert args["type"] == "invoice" and secret == "fixture-only"
        return pages[args["page"]]

    monkeypatch.setattr(export, "rest_call", billing)

    async def exercise():
        assert list(await export.invoice_catalog(integration, tools[0], "fixture-only")) == [41, 42]
        pages[2]["data"][0]["id"] = 41
        with pytest.raises(AdapterError, match="duplicate"):
            await export.invoice_catalog(integration, tools[0], "fixture-only")

    asyncio.run(exercise())


def test_retry_verifies_uploaded_pdf_without_duplicate(tmp_path, monkeypatch):
    pdf = b"%PDF-1.7\nexport-fixture"
    integration, definitions = registry_entries("staging", None)
    tools = {item.name: item for item in definitions}

    async def download(_integration, _tool, args, *, secret, pdf_limit):
        assert args == {"id": 31} and pdf_limit == export.PDF_LIMIT
        return {"status": "ready", "base64": base64.b64encode(pdf).decode()}

    monkeypatch.setattr(export, "rest_call", download)

    class Writer:
        def __init__(self):
            self.files = {}
            self.created = 0

        async def list_children(self, parent, extra_query=""):
            return [record for record in self.files.values() if parent in record["parents"]]

        async def generate_id(self):
            return f"drive-fixture-{self.created + 1}"

        async def create(self, metadata, pdf=None):
            self.created += 1
            if pdf is None:
                record = {**metadata, "capabilities": {"canAddChildren": True}}
            else:
                record = {**metadata, "md5Checksum": hashlib.md5(pdf, usedforsecurity=False).hexdigest()}
            self.files[metadata["id"]] = record
            if pdf:
                raise httpx.ReadTimeout("simulated lost upload response")
            return record

    writer = Writer()
    journal = tmp_path / "manifest.sqlite"

    async def exercise():
        kwargs = dict(writer=writer, tenant="staging", root="root", integration=integration, tools=tools,
                      billing_key="fixture", invoices={31: {"invoice_number": "IN-31"}})
        with pytest.raises(httpx.ReadTimeout):
            await export.export_invoices(journal=export.Journal(journal), **kwargs)
        result = await export.export_invoices(journal=export.Journal(journal), **kwargs)
        assert result["uploaded"] == 0 and result["already_verified"] == 1
        assert writer.created == 2

    asyncio.run(exercise())


def test_upload_conflict_is_checked_using_reserved_id(monkeypatch):
    checks = []

    async def token(_client, _connection, *, write=False):
        assert write
        return "fixture-token"

    monkeypatch.setattr(export, "access_token", token)

    def google(request):
        checks.append((request.method, request.url.path))
        if request.method == "POST":
            assert request.url.params["uploadType"] == "multipart"
            assert request.headers["Content-Type"].startswith("multipart/related; boundary=")
            assert b'%PDF-1.7' in request.content
            return httpx.Response(409)
        return httpx.Response(200, json={"id": "reserved"})

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.MockTransport(google)) as client:
            writer = export.DriveWriter(client, {"mode": "authorized_user"})
            assert await writer.create({"id": "reserved"}, b"%PDF-1.7") == {"id": "reserved"}
    asyncio.run(exercise())
    assert checks == [("POST", "/upload/drive/v3/files"), ("GET", "/drive/v3/files/reserved")]


def test_authorized_user_uses_google_refresh_endpoint():
    connection = google_drive.prepare_connection(
        '{"type":"authorized_user","client_id":"fixture.apps.googleusercontent.com",'
        '"client_secret":"fixture-secret","refresh_token":"fixture-refresh"}', "root-folder",
    )

    def endpoint(request):
        assert str(request.url) == google_drive.TOKEN_URL
        assert b"grant_type=refresh_token" in request.content
        assert b"refresh_token=fixture-refresh" in request.content
        return httpx.Response(200, json={"access_token": "fixture-token", "scope": google_drive.WRITE_SCOPE})

    async def exercise():
        import json
        async with httpx.AsyncClient(transport=httpx.MockTransport(endpoint)) as client:
            assert await google_drive.access_token(client, json.loads(connection), write=True) == "fixture-token"
    asyncio.run(exercise())
