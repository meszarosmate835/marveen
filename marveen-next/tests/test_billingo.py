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
