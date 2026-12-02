# MCP adapter development

Configure an exact reviewed REST hostname, tenant, origin-relative path and JSON request and response schemas. Runtime calls use GET over HTTPS. Path arguments are single safe identifiers and query arguments are scalar. Use the credential file in the corresponding tenant integration. Stdio aliases point to an exact upstream tool exposed by a trusted, installed executable. Review the executable, each argument and the upstream operation's actual side effects before allowing it.

Generate disabled proposals from a local OpenAPI 3.1 JSON file:

```sh
python -m marveen_coordinator propose-openapi spec.json --tenant staging \
  --integration example --select '/items/{id}' get_item
```

The importer accepts selected GET operations with inline scalar path/query parameters and an inline JSON object response schema. Review the schema and upstream behavior, then add the proposal to the editable operator registry, enable it and grant callers access explicitly. Test with fixtures for clock timeouts, response size, cross-tenant access and malformed arguments.

## Billingo v3 staging

Generate five disabled JSON read tools for a company with its own API key:

```sh
python -m marveen_coordinator propose-billingo --tenant company_a \
  --secret-file /config/company-a-billingo.token
```

The proposal covers document, partner and product listing and document and partner lookup. Merge the returned `rest` and `tools` arrays into the operator registry, review the data access and enable the required aliases for the company. Use a Billingo test account and a tenant-scoped read credential for validation. Invoice PDF retrieval and dedicated payment/NAV status endpoints remain open.

The inspected Billingo MCP candidate at `5f3a56d382173824233614792ad32b19c56f18c1` is MIT-licensed. It exposes financial write operations and its PDF helper accepts a local output path. The current coordinator uses its own constrained HTTP GET adapter and relies on the official v3 API contract. The NAV candidate at `11ab34ca44c999a8e564064a0d317883c03c79db` declares MIT in package metadata and lacks a standalone license file at this revision. It bundles submission operations with read operations. Adoption is pending license confirmation, protocol interoperability tests and process isolation.

- [Billingo v3 developer documentation](https://developers.billingo.hu/post/api-v3)
- [Billingo MCP candidate](https://github.com/Szotasz/billingo-mcp)
- [NAV MCP candidate](https://github.com/Szotasz/nav-online-invoice-mcp)
- [Official NAV Online Invoice schemas and documentation](https://github.com/nav-gov-hu/Online-Invoice)

## Remote upstream MCP

Add a `remote` registry entry with an exact DNS hostname, initial path, tenant, integration ID and upstream credential file. The default `transport` is `streamable-http`. Set `sse` for a legacy upstream. For each reviewed read tool, add a `kind: remote` registry alias with the exact `upstream_tool` name and a reviewed input and output schema. Text-only results map to an object containing `text`. For SSE the upstream's message endpoint must stay on the same HTTPS origin.
