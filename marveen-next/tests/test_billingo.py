import asyncio

import httpx
from jsonschema import Draft202012Validator
from pytest import raises

from marveen_coordinator import adapters
from marveen_coordinator.billingo import registry_entries


def test_billingo_scoped_rest_paths_and_schema(tmp_path, monkeypatch):
    key_path = tmp_path / "company.key"
    key_path.write_text("billingo-fixture-key")
    integration, tools = registry_entries("company", key_path)
    by_name = {tool.name: tool for tool in tools}
    get_document = by_name["billingo__get_document"]
    list_documents = by_name["billingo__list_documents"]
    client_class = httpx.AsyncClient
    calls = []

    async def resolve(host):
        assert host == "api.billingo.hu"
        return "8.8.8.8"

    def handler(request):
        calls.append(request)
        content = b'{"id":42,"payment_status":"paid"}'
        if request.url.path == "/v3/documents":
            content = b'{"data":[{"id":42}]}'
        return httpx.Response(200, stream=httpx.ByteStream(content))

    def client(**kwargs):
        assert kwargs == {"trust_env": False, "follow_redirects": False}
        return client_class(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(adapters, "resolve_public_address", resolve)
    monkeypatch.setattr(adapters.httpx, "AsyncClient", client)

    async def run():
        result = await adapters.rest_call(integration, get_document, {"id": 42})
        assert result["payment_status"] == "paid"
        assert Draft202012Validator(get_document.output_schema).is_valid(result)
        assert not Draft202012Validator(get_document.output_schema).is_valid({"unknown": 42})
        result = await adapters.rest_call(integration, list_documents, {"page": 2, "type": "invoice"})
        assert Draft202012Validator(list_documents.output_schema).is_valid(result)
        with raises(adapters.AdapterError):
            await adapters.rest_call(integration, get_document, {"id": "../escape"})

    asyncio.run(run())
    assert len(calls) == 2
    assert str(calls[0].url) == "https://8.8.8.8/v3/documents/42"
    assert calls[0].headers["host"] == "api.billingo.hu"
    assert calls[0].extensions["sni_hostname"] == "api.billingo.hu"
    assert calls[0].headers["X-API-KEY"] == "billingo-fixture-key"
    assert str(calls[1].url) == "https://8.8.8.8/v3/documents?page=2&type=invoice"
    assert all(call.method == "GET" for call in calls)
    assert all(tool.tenant == "company" and tool.risk == "L1" and not tool.enabled for tool in tools)


def test_billingo_3014_contract(tmp_path):
    from jsonschema import FormatChecker
    from marveen_coordinator.__main__ import init_billingo
    from marveen_coordinator.config import Settings

    key = tmp_path / "billingo.key"
    key.write_text("test-only-billingo-key")
    _, tools = registry_entries("company", key)
    catalog = {tool.name: tool for tool in tools}
    docs = Draft202012Validator(catalog["billingo__list_documents"].input_schema, format_checker=FormatChecker())
    assert docs.is_valid({
        "page": 2, "per_page": 100, "type": "proforma", "payment_status": "partially_paid",
        "start_year": 2026, "start_number": 10, "paid_end_date": "2026-12-02",
    })
    for args in ({"per_page": 101}, {"start_year": 2026}, {"partner_id": 0}, {"paid_end_date": "2026-02-31"},
                 {"payment_status": "unknown"}, {"unexpected": True}):
        assert not docs.is_valid(args)
    assert catalog["billingo__get_nav_status"].path == "/v3/documents/{id}/online-szamla"
    assert catalog["billingo__get_payments"].path == "/v3/documents/{id}/payments"
    assert catalog["billingo__download_document"].path == "/v3/documents/{id}/download"

    root = tmp_path / "instance"
    path = init_billingo(root, "company", key)
    config_text = path.read_text()
    settings = Settings.model_validate_json(config_text)
    assert len(settings.tools) == 12
    assert all(tool.enabled and tool.kind == "rest" and tool.risk == "L1" for tool in settings.tools)
    assert set(settings.principals[0].tools) == catalog.keys()
    assert settings.principals[0].token_file.stat().st_mode & 0o777 == 0o600
    assert "test-only-billingo-key" not in config_text
    with raises(FileExistsError):
        init_billingo(root, "company", key)


def test_billingo_payment_list_and_pdf_responses(tmp_path, monkeypatch):
    import base64

    key = tmp_path / "billingo.key"
    key.write_text("billingo-fixture-key")
    integration, tools = registry_entries("company", key)
    catalog = {tool.name: tool for tool in tools}
    download = catalog["billingo__download_document"]
    payments = catalog["billingo__get_payments"]
    pdf = b"%PDF-1.7\nfixture\n"
    json_headers = {"Content-Type": "application/json"}
    pdf_headers = {"Content-Type": "application/pdf"}
    client_class = httpx.AsyncClient

    async def resolve(host):
        return "8.8.8.8"

    def handler(request):
        assert request.method == "GET"
        if request.url.path.endswith("/payments"):
            return httpx.Response(200, stream=httpx.ByteStream(
                b'[{"date":"2026-12-02","price":1500,"payment_method":"wire_transfer","voucher_number":null}]'
            ))
        assert request.headers["Accept"] == "application/pdf, application/json"
        document_id = request.url.path.split("/")[-2]
        if document_id == "1":
            return httpx.Response(200, headers=pdf_headers, stream=httpx.ByteStream(pdf))
        if document_id == "2":
            return httpx.Response(202, headers=json_headers, stream=httpx.ByteStream(b'{"message":"ready later"}'))
        if document_id == "3":
            return httpx.Response(200, headers=pdf_headers, stream=httpx.ByteStream(b"not a PDF"))
        if document_id == "4":
            return httpx.Response(
                200, headers=pdf_headers, stream=httpx.ByteStream(pdf + b"x" * adapters.MAX_PDF_BYTES)
            )
        return httpx.Response(200, headers=json_headers, stream=httpx.ByteStream(b'{}'))

    monkeypatch.setattr(adapters, "resolve_public_address", resolve)
    monkeypatch.setattr(adapters.httpx, "AsyncClient",
                        lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs))

    async def run():
        result = await adapters.rest_call(integration, payments, {"id": 1})
        assert result["items"][0]["price"] == 1500
        assert Draft202012Validator(payments.output_schema).is_valid(result)
        result = await adapters.rest_call(integration, download, {"id": 1})
        assert result["status"] == "ready" and base64.b64decode(result["base64"]) == pdf
        assert Draft202012Validator(download.output_schema).is_valid(result)
        result = await adapters.rest_call(integration, download, {"id": 2})
        assert result == {"status": "pending"}
        for identifier in (3, 4, 5):
            with raises(adapters.AdapterError):
                await adapters.rest_call(integration, download, {"id": identifier})

    asyncio.run(run())


def test_standalone_billingo_exposes_document_download_over_mcp(tmp_path, monkeypatch):
    import base64
    from types import SimpleNamespace

    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from marveen_coordinator.__main__ import init_billingo
    from marveen_coordinator.config import Settings
    from marveen_coordinator.server import create_app

    key = tmp_path / "billingo.key"
    key.write_text("test-only-billingo-key")
    config_file = init_billingo(tmp_path / "instance", "company", key)
    settings = Settings.model_validate_json(config_file.read_bytes())
    app = create_app(settings)
    pdf = b"%PDF-1.7\n" + b"x" * (adapters.MAX_OUTPUT_BYTES + 1)

    async def resolve(host):
        assert host == "api.billingo.hu"
        return "8.8.8.8"

    def handler(request):
        assert request.url.path == "/v3/documents/32/download"
        assert request.headers["X-API-KEY"] == "test-only-billingo-key"
        return httpx.Response(200, headers={"Content-Type": "application/pdf"}, stream=httpx.ByteStream(pdf))

    def upstream_client(**kwargs):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(adapters, "resolve_public_address", resolve)
    monkeypatch.setattr(adapters, "httpx", SimpleNamespace(AsyncClient=upstream_client))

    async def run():
        base_url = "http://127.0.0.1:8766"
        token = settings.principals[0].token_file.read_text().strip()
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), headers={"Authorization": f"Bearer {token}"},
            ) as client:
                async with streamable_http_client(f"{base_url}/mcp", http_client=client) as (read, write, _):
                    async with ClientSession(read, write) as mcp:
                        await mcp.initialize()
                        tools = (await mcp.list_tools()).tools
                        assert len(tools) == 12 and all(tool.annotations.readOnlyHint for tool in tools)
                        result = await mcp.call_tool("billingo__download_document", {"id": 32})
                        assert not result.isError
                        assert base64.b64decode(result.structuredContent["base64"]) == pdf
                        denied = await mcp.call_tool("billingo__create_document", {})
                        assert denied.isError and denied.content[0].text == "Tool unavailable"

    asyncio.run(run())
