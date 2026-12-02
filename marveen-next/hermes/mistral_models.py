"""List available Mistral model IDs and capabilities without sending an inference request."""

import argparse
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MODELS_URL = "https://api.mistral.ai/v1/models"
CAPABILITIES = (
    "completion_chat", "completion_fim", "function_calling", "embedding",
    "vision", "ocr", "audio_transcription", "audio_speech",
)
MAX_CATALOG_BYTES = 2 * 1024 * 1024


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def discover(key: str, required: tuple[str, ...] = ()) -> list[dict]:
    key = key.strip()
    if not key or len(key) > 1024 or not key.isascii() or any(char.isspace() for char in key):
        raise ValueError("invalid Mistral credential")
    request = Request(MODELS_URL, headers={"Authorization": f"Bearer {key}", "Accept": "application/json"})
    opener = build_opener(ProxyHandler({}), NoRedirects())
    with opener.open(request, timeout=15) as response:
        payload = response.read(MAX_CATALOG_BYTES + 1)
    if len(payload) > MAX_CATALOG_BYTES:
        raise ValueError("Mistral model catalog exceeds the response limit")
    catalog = json.loads(payload)
    records = catalog.get("data") if isinstance(catalog, dict) else catalog
    if not isinstance(records, list):
        raise ValueError("Mistral returned an invalid catalog")
    models = {}
    for model in records:
        if not isinstance(model, dict) or not isinstance(model.get("id"), str):
            continue
        if model.get("archived") is True or model.get("internal") is True:
            continue
        capabilities = model.get("capabilities")
        if not isinstance(capabilities, dict):
            continue
        available = [name for name in CAPABILITIES if capabilities.get(name) is True]
        if all(name in available for name in required):
            models[model["id"]] = available
    return [{"id": name, "capabilities": models[name]} for name in sorted(models)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", type=Path, help="private file containing the raw Mistral key")
    parser.add_argument("--require", action="append", default=[], choices=CAPABILITIES)
    args = parser.parse_args()
    try:
        if args.key_file:
            with args.key_file.open(encoding="utf-8") as file:
                key = file.read(1025)
        else:
            key = os.environ.get("MISTRAL_API_KEY", "")
        result = discover(key, tuple(args.require))
    except URLError as error:
        status = getattr(error, "code", "unavailable")
        parser.exit(1, f"Mistral catalog request failed (HTTP status {status})\n")
    except (OSError, ValueError):
        parser.exit(1, "Mistral catalog could not be read with the supplied credential\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
