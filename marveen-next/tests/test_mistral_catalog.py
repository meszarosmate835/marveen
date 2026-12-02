import io
import json

import pytest

from hermes import mistral_models


def test_catalog_discovers_only_available_matching_models(monkeypatch):
    queries = []
    package = {
        "data": [
            {"id": "test-vector", "capabilities": {"embedding": True}},
            {"id": "test-chat", "capabilities": {"completion_chat": True, "function_calling": True}},
            {"id": "test-archived", "archived": True, "capabilities": {"completion_chat": True}},
        ],
    }

    class Client:
        def open(self, request, timeout):
            queries.append(request)
            assert timeout == 15
            return io.BytesIO(json.dumps(package).encode())

    monkeypatch.setattr(mistral_models, "build_opener", lambda *handlers: Client())
    assert mistral_models.discover("mistral-catalog-fixture", ("function_calling",)) == [
        {"id": "test-chat", "capabilities": ["completion_chat", "function_calling"]},
    ]
    assert queries[0].full_url == "https://api.mistral.ai/v1/models"
    assert queries[0].get_method() == "GET"
    assert queries[0].get_header("Authorization") == "Bearer mistral-catalog-fixture"
    with pytest.raises(ValueError):
        mistral_models.discover(" ")
    assert len(queries) == 1
