"""Reviewed Billingo v3 JSON read operations."""

from pathlib import Path

from .config import RestIntegration, ToolConfig

POSITIVE_ID = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
PAGINATION = {"page": POSITIVE_ID, "per_page": {"type": "integer", "minimum": 1, "maximum": 25}}
DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
LIST_RESULT = {"type": "object", "properties": {"data": {"type": "array"}}, "required": ["data"]}
DETAIL_RESULT = {"type": "object", "properties": {"id": POSITIVE_ID}, "required": ["id"]}


def registry_entries(tenant: str, secret_file: Path) -> tuple[RestIntegration, list[ToolConfig]]:
    integration = RestIntegration(
        id="billingo", tenant=tenant, host="api.billingo.hu",
        upstream_token_file=secret_file, authentication="x-api-key",
    )
    tools = []
    list_endpoints = (
        ("documents", {"type": {"enum": ["invoice", "receipt"]}, "start_date": DATE,
                       "end_date": DATE, "payment_status": {"enum": ["paid", "outstanding", "expired"]}}),
        ("partners", {}),
        ("products", {}),
    )
    for collection, filters in list_endpoints:
        properties = {**PAGINATION, **filters}
        tools.append(ToolConfig(
            name=f"billingo__list_{collection}", description=f"List Billingo {collection} for the caller's company.",
            tenant=tenant, risk="L1", kind="rest", integration="billingo",
            path=f"/v3/{collection}", query=tuple(properties), output_schema=LIST_RESULT,
            input_schema={"type": "object", "properties": properties, "additionalProperties": False},
        ))
    for collection, entity in (("documents", "document"), ("partners", "partner")):
        tools.append(ToolConfig(
            name=f"billingo__get_{entity}", description=f"Retrieve a Billingo {entity} for the caller's company.",
            tenant=tenant, risk="L1", kind="rest", integration="billingo",
            path=f"/v3/{collection}/{{id}}", output_schema=DETAIL_RESULT,
            input_schema={"type": "object", "properties": {"id": POSITIVE_ID}, "required": ["id"],
                          "additionalProperties": False},
        ))
    return integration, tools
