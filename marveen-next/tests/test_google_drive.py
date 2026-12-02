import asyncio
import json
from types import SimpleNamespace
from urllib.parse import parse_qs

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import httpx
import jwt
import pytest

from marveen_coordinator import google_drive, server
from marveen_coordinator.adapters import AdapterError
from marveen_coordinator.config import Settings


@pytest.fixture
def service_account():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode("ascii")
    return {
        "type": "service_account",
        "client_email": "drive-fixture@project-fixture.iam.gserviceaccount.com",
        "private_key": pem,
        "token_uri": "https://ignored.invalid/token",
    }, private.public_key()


def test_drive_oauth_scope_search_and_read_are_limited_to_the_shared_folder(monkeypatch, service_account):
    account, public_key = service_account
    calls = []

    def handler(request):
        calls.append(request)
        if str(request.url) == google_drive.TOKEN_URL:
            assert request.method == "POST"
            form = parse_qs(request.content.decode("ascii"))
            claims = jwt.decode(form["assertion"][0], public_key, algorithms=["RS256"],
                                audience=google_drive.TOKEN_URL)
            assert claims["scope"] == google_drive.SCOPE and claims["iss"] == account["client_email"]
            assert "sub" not in claims
            return httpx.Response(200, json={"access_token": "fixture-oauth-token"})
        assert request.method == "GET" and request.url.host == "www.googleapis.com"
        assert request.headers["authorization"] == "Bearer fixture-oauth-token"
        if request.url.path.endswith("/export"):
            assert request.url.params["mimeType"] == "text/plain"
            return httpx.Response(200, stream=httpx.ByteStream(b"Shared fixture document"))
        if request.url.path.endswith("/files"):
            assert request.url.params["q"] == "'folder-fixture' in parents and trashed = false"
            assert request.url.params["pageSize"] == "3"
            return httpx.Response(200, json={"files": [
                {"id": "inside", "parents": ["folder-fixture"]}, {"id": "outside", "parents": ["another"]},
            ], "nextPageToken": "next-fixture"})
        file_id = request.url.path.split("/")[-1]
        parents = ["folder-fixture"] if file_id == "inside" else ["another"]
        return httpx.Response(200, json={"id": file_id, "parents": parents, "mimeType": google_drive.DOCS_TYPE})

    monkeypatch.setattr(google_drive, "httpx", SimpleNamespace(
        AsyncClient=lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs),
    ))
    connection = google_drive.prepare_connection(json.dumps(account), "folder-fixture")
    tools = google_drive.google_drive_tools("staging")

    async def exercise():
        listed = await google_drive.drive_call(tools["google_drive__list_files"], {"page_size": 3}, connection)
        assert [file["id"] for file in listed["files"]] == ["inside"]
        assert listed["nextPageToken"] == "next-fixture"
        result = await google_drive.drive_call(tools["google_drive__read_text"], {"file_id": "inside"}, connection)
        assert result == {"text": "Shared fixture document"}
        with pytest.raises(AdapterError, match="outside"):
            await google_drive.drive_call(tools["google_drive__read_text"], {"file_id": "outside"}, connection)

    asyncio.run(exercise())
    assert len([item for item in calls if item.url.path.endswith("/export")]) == 1


def test_dashboard_drive_upload_encrypts_credentials_and_grants_only_selected_agent(tmp_path, service_account):
    account, _ = service_account
    key_path = tmp_path / "master.key"
    key_path.write_bytes(Fernet.generate_key())
    principals = []
    for identity, letter, role in (("operator", "x", "administrator"), ("marketing", "m", "agent"), ("other", "o", "agent")):
        token = tmp_path / identity
        token.write_text(letter * 43)
        principals.append(dict(id=identity, role=role, tenant="staging", token_file=token))
    settings = Settings.model_validate(dict(principals=principals, tools=[], audit_db=tmp_path / "audit.db"))
    app = server.create_app(settings, vault_key_file=key_path)
    base = "http://127.0.0.1:8765"
    headers = {"Authorization": f"Bearer {'x' * 43}", "Origin": base}
    path = "/admin/integrations/google_drive"

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base) as client:
            response = await client.post(path, headers=headers, json={
                "principal": "marketing", "folder": "shared-folder-fixture", "credentials": json.dumps(account),
            })
            assert response.status_code == 200 and response.json()["principal"] == "marketing"
            assert account["client_email"] not in response.text
            catalog = (await client.get("/admin/catalog", headers=headers)).json()
            assert len(catalog["tools"]) == 3 and catalog["integrations"] == ["google_drive"]
            coordinator = server.Coordinator(settings, key_path)
            assert len(coordinator.visible(settings.principals[1])) == 3
            assert coordinator.visible(settings.principals[2]) == []
            ciphertext = (tmp_path / "integration-vault.sqlite").read_bytes()
            assert account["client_email"].encode() not in ciphertext and b"shared-folder-fixture" not in ciphertext
            assert b"BEGIN PRIVATE KEY" not in ciphertext
            assert (await client.delete(path, headers=headers)).status_code == 200
            assert coordinator.visible(settings.principals[1]) == []

    asyncio.run(exercise())
