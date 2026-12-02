# MCP adapter development

Configure an exact reviewed REST hostname, tenant, origin-relative path and JSON request and response schemas. Runtime calls use GET over HTTPS. Path arguments are single safe identifiers and query arguments are scalar. Use the credential file in the corresponding tenant integration. Stdio aliases point to an exact upstream tool exposed by a trusted, installed executable. Review the executable, each argument and the upstream operation's actual side effects before allowing it.

Generate disabled proposals from a local OpenAPI 3.1 JSON file:

```sh
python -m marveen_coordinator propose-openapi spec.json --tenant staging \
  --integration example --select '/items/{id}' get_item
```

The importer accepts selected GET operations with inline scalar path/query parameters and an inline JSON object response schema. Review the schema and upstream behavior, then add the proposal to the editable operator registry, enable it and grant callers access explicitly. Test with fixtures for clock timeouts, response size, cross-tenant access and malformed arguments.
