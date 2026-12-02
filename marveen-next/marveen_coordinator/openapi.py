"""Generate disabled proposals for an explicit subset of OpenAPI 3.1 GET operations."""

from typing import Any

from .config import ToolConfig


def propose(
    document: dict, *, tenant: str, integration: str, selections: dict[str, str],
) -> list[ToolConfig]:
    if not str(document.get("openapi", "")).startswith("3.1.") or not selections:
        raise ValueError("select at least one operation from an OpenAPI 3.1 document")
    proposals = []
    for path, name in selections.items():
        path_item = document["paths"][path]
        operation = path_item["get"]
        schema: dict[str, Any] = {"type": "object", "additionalProperties": False, "properties": {}}
        required = []
        parameters = {}
        for parameter in path_item.get("parameters", []) + operation.get("parameters", []):
            if parameter["in"] not in {"path", "query"}:
                raise ValueError("only path and query parameter declarations are supported")
            parameters[parameter["in"], parameter["name"]] = parameter
        query = []
        for (location, field), parameter in parameters.items():
            field_schema = parameter["schema"]
            if field in schema["properties"] or field_schema.get("type") not in {"boolean", "integer", "number", "string"}:
                raise ValueError("only uniquely named scalar parameters are supported")
            schema["properties"][field] = field_schema
            if location == "path" or parameter.get("required"):
                required.append(field)
            if location == "query":
                query.append(field)
        if required:
            schema["required"] = required
        output = operation["responses"]["200"]["content"]["application/json"]["schema"]
        proposals.append(ToolConfig(
            kind="rest", integration=integration, tenant=tenant, name=f"{integration}__{name}",
            description=operation.get("summary") or operation.get("operationId") or f"GET {path}",
            risk="L1", path=path, query=tuple(query), enabled=False,
            input_schema=schema, output_schema=output,
        ))
    return proposals
