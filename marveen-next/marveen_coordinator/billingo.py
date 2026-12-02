"""Reviewed read operations from the Billingo v3.0.14 OpenAPI contract."""

from pathlib import Path

from .config import RestIntegration, ToolConfig

POSITIVE_ID = {"type": "integer", "minimum": 1, "maximum": 2**53 - 1}
PAGINATION = {"page": POSITIVE_ID, "per_page": {"type": "integer", "minimum": 1, "maximum": 100}}
DATE = {"type": "string", "format": "date", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
QUERY = {"type": "string", "maxLength": 512}
PAYMENT_METHODS = {
    "type": "string",
    "enum": """
    aruhitel bankcard barion barter cash cash_on_delivery coupon elore_utalas ep_kartya
    kompenzacio levonas online_bankcard other paylike payoneer paypal paypal_utolag payu
    pick_pack_pont postai_csekk postautalvany skrill szep_card transferwise upwork utalvany
    valto wire_transfer
    """.split(),
}
DOCUMENT_TYPES = {
    "type": "string",
    "enum": """
    advance cancellation cert_of_completion d_cert_of_completion dossier draft draft_offer
    draft_order_form draft_waybill invoice modification offer order_form proforma receipt
    receipt_cancellation waybill
    """.split(),
}
DOCUMENT_FILTERS = {
    "block_id": POSITIVE_ID,
    "partner_id": POSITIVE_ID,
    "payment_method": PAYMENT_METHODS,
    "payment_status": {"type": "string", "enum": ["expired", "none", "outstanding", "paid", "partially_paid"]},
    "start_date": DATE,
    "end_date": DATE,
    "start_number": POSITIVE_ID,
    "end_number": POSITIVE_ID,
    "start_year": POSITIVE_ID,
    "end_year": POSITIVE_ID,
    "type": DOCUMENT_TYPES,
    "query": QUERY,
    "paid_start_date": DATE,
    "paid_end_date": DATE,
    "fulfillment_start_date": DATE,
    "fulfillment_end_date": DATE,
    "last_modified_date": {"type": "string", "maxLength": 64, "description": "Last modification date and time."},
}
LIST_RESULT = {
    "type": "object",
    "properties": {
        "data": {"type": "array", "items": {"type": "object"}},
        **{key: {"type": "integer"} for key in ("total", "per_page", "current_page", "last_page")},
        **{key: {"type": ["string", "null"]} for key in ("prev_page_url", "next_page_url")},
    },
    "required": ["data"],
}
DETAIL_RESULT = {"type": "object", "properties": {"id": POSITIVE_ID}, "required": ["id"]}
PAYMENTS_RESULT = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "date": DATE,
            "price": {"type": "number"},
            "payment_method": PAYMENT_METHODS,
            "voucher_number": {"type": ["string", "null"]},
            "conversion_rate": {"type": ["number", "null"]},
        },
        "required": ["date", "price", "payment_method"],
    }}},
    "required": ["items"],
}
NAV_RESULT = {
    "type": "object",
    "properties": {
        "transaction_id": {"type": ["string", "null"]},
        "status": {"type": "string"},
        "messages": {"type": "array", "items": {"type": "object"}},
    },
}
PDF_RESULT = {
    "type": "object",
    "properties": {
        "status": {"enum": ["ready", "pending"]},
        "mime_type": {"const": "application/pdf"},
        "base64": {"type": "string", "contentEncoding": "base64", "minLength": 1},
    },
    "required": ["status"],
    "if": {"properties": {"status": {"const": "ready"}}},
    "then": {"required": ["mime_type", "base64"]},
    "additionalProperties": False,
}


def registry_entries(tenant: str, secret_file: Path | None) -> tuple[RestIntegration, list[ToolConfig]]:
    integration = RestIntegration(
        id="billingo", tenant=tenant, host="api.billingo.hu",
        upstream_token_file=secret_file, authentication="x-api-key",
    )
    tools = []
    list_endpoints = (
        ("documents", DOCUMENT_FILTERS),
        ("partners", {"query": QUERY}),
        ("products", {"query": QUERY}),
        ("document-blocks", {"type": {"type": "string", "enum": [
            "certificate_of_completion", "dossier", "invoice", "offer", "order_form", "receipt", "waybill",
        ]}}),
        ("bank-accounts", {}),
    )
    for collection, filters in list_endpoints:
        properties = {**PAGINATION, **filters}
        input_schema = {"type": "object", "properties": properties, "additionalProperties": False}
        if collection == "documents":
            input_schema["dependentRequired"] = {
                "start_number": ["start_year"], "start_year": ["start_number"],
                "end_number": ["end_year"], "end_year": ["end_number"],
            }
        tools.append(ToolConfig(
            name=f"billingo__list_{collection.replace('-', '_')}",
            description=f"List Billingo {collection.replace('-', ' ')} for the caller's company.",
            tenant=tenant, risk="L1", kind="rest", integration="billingo",
            path=f"/v3/{collection}", query=tuple(properties), output_schema=LIST_RESULT,
            input_schema=input_schema,
        ))
    detail_endpoints = (
        ("get_document", "documents/{id}", "Retrieve a Billingo document.", DETAIL_RESULT, "json"),
        ("get_partner", "partners/{id}", "Retrieve a Billingo partner.", DETAIL_RESULT, "json"),
        ("get_product", "products/{id}", "Retrieve a Billingo product.", DETAIL_RESULT, "json"),
        ("get_bank_account", "bank-accounts/{id}", "Retrieve a Billingo bank account.", DETAIL_RESULT, "json"),
        ("get_payments", "documents/{id}/payments", "Retrieve a document's payment history.", PAYMENTS_RESULT, "json_array"),
        ("get_nav_status", "documents/{id}/online-szamla", "Retrieve a document's NAV status.", NAV_RESULT, "json"),
        ("download_document", "documents/{id}/download", "Retrieve a PDF as base64, or return pending.", PDF_RESULT, "pdf"),
    )
    for name, path, description, output_schema, response_format in detail_endpoints:
        tools.append(ToolConfig(
            name=f"billingo__{name}", description=description,
            tenant=tenant, risk="L1", kind="rest", integration="billingo", path=f"/v3/{path}",
            output_schema=output_schema, response_format=response_format,
            input_schema={"type": "object", "properties": {"id": POSITIVE_ID}, "required": ["id"],
                          "additionalProperties": False},
        ))
    return integration, tools
