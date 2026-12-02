from pathlib import Path
from typing import Annotated, Any, Literal
import re

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, model_validator

Slug = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
ToolName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,47}__[a-z][a-z0-9_]{0,47}$")]
EnvName = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{0,79}$")]
PLACEHOLDER = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
OBJECT_SCHEMA = {"type": "object", "additionalProperties": False}


def validate_schema(schema: dict[str, Any]) -> None:
    stack: list[Any] = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if {"$ref", "$dynamicRef", "$recursiveRef"} & node.keys():
                raise ValueError("schema references are unsupported")
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    if schema.get("type") != "object":
        raise ValueError("schema root must be an object")
    Draft202012Validator.check_schema(schema)


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False, frozen=True)


class Principal(ConfigModel):
    id: Slug
    role: Literal["administrator", "integration_manager", "auditor", "agent", "reader"]
    token_file: Path
    tenant: Slug
    tools: tuple[ToolName, ...] = ()


class ToolConfig(ConfigModel):
    name: ToolName
    description: Annotated[str, Field(min_length=1, max_length=512)]
    tenant: Slug
    risk: Literal["L0", "L1"]
    input_schema: dict[str, Any] = Field(default_factory=lambda: dict(OBJECT_SCHEMA))
    output_schema: dict[str, Any] = Field(default_factory=lambda: {"type": "object"})
    kind: Literal["local", "rest", "stdio", "remote", "google_drive"]
    integration: Slug
    timeout: Annotated[float, Field(gt=0, le=30)] = 5
    path: str | None = None
    query: tuple[str, ...] = ()
    response_format: Literal["json", "json_array", "pdf"] = "json"
    upstream_tool: str | None = None
    enabled: bool = False

    @model_validator(mode="after")
    def check_fields(self):
        validate_schema(self.input_schema)
        validate_schema(self.output_schema)
        if self.input_schema.get("additionalProperties") is not False:
            raise ValueError("additional input properties must be denied")
        properties = self.input_schema.get("properties", {})
        if not self.name.startswith(self.integration + "__"):
            raise ValueError("tool name must start with its integration namespace")
        if self.kind == "rest":
            if self.path is None or not re.fullmatch(r"/[a-zA-Z0-9_./{}-]*", self.path):
                raise ValueError("REST paths must be origin-relative")
            if "//" in self.path or set(self.path.split("/")) & {".", ".."}:
                raise ValueError("invalid REST path")
            template_fields = PLACEHOLDER.findall(self.path)
            stripped = PLACEHOLDER.sub("", self.path)
            if "{" in stripped or "}" in stripped:
                raise ValueError("invalid REST path template")
            if not set(template_fields) <= set(self.input_schema.get("required", [])):
                raise ValueError("REST path fields must be required input")
            if set(template_fields) & set(self.query) or set(template_fields) | set(self.query) != set(properties):
                raise ValueError("REST schema fields must map to path or query")
        elif self.path is not None or self.query or self.response_format != "json":
            raise ValueError("only REST tools may set path, query and response format")
        if bool(self.upstream_tool) != (self.kind in {"stdio", "remote"}):
            raise ValueError("MCP proxy tools require an exact upstream tool name")
        return self


class RestIntegration(ConfigModel):
    id: Slug
    tenant: Slug
    host: str
    upstream_token_file: Path | None = None
    authentication: Literal["bearer", "x-api-key"] = "bearer"

    @model_validator(mode="after")
    def check_host(self):
        if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}", self.host):
            raise ValueError("REST hosts must be exact DNS names")
        return self


class StdioIntegration(ConfigModel):
    id: Slug
    tenant: Slug
    executable: Path
    args: tuple[str, ...] = ()
    environment_files: dict[EnvName, Path] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_executable(self):
        if not self.executable.is_absolute():
            raise ValueError("stdio requires an absolute executable")
        return self


class RemoteIntegration(RestIntegration):
    path: Annotated[str, Field(pattern=r"^/[A-Za-z0-9_/-]*$")]
    transport: Literal["streamable-http", "sse"] = "streamable-http"

    @model_validator(mode="after")
    def check_path(self):
        if "//" in self.path:
            raise ValueError("remote MCP paths must be origin-relative")
        return self


class Settings(ConfigModel):
    principals: tuple[Principal, ...]
    tools: tuple[ToolConfig, ...]
    rest: tuple[RestIntegration, ...] = ()
    stdio: tuple[StdioIntegration, ...] = ()
    remote: tuple[RemoteIntegration, ...] = ()
    audit_db: Path
    allowed_hosts: tuple[str, ...] = ("127.0.0.1:*", "localhost:*")
    calls_per_minute: Annotated[int, Field(ge=1, le=1000)] = 30
    concurrent_calls: Annotated[int, Field(ge=1, le=64)] = 8

    @model_validator(mode="after")
    def check_references(self):
        integrations = {("rest", item.tenant, item.id) for item in self.rest}
        integrations.update(("stdio", item.tenant, item.id) for item in self.stdio)
        integrations.update(("remote", item.tenant, item.id) for item in self.remote)
        for entries, keys in (
            (self.principals, {item.id for item in self.principals}),
            (self.tools, {(item.tenant, item.name) for item in self.tools}),
            (self.rest + self.stdio + self.remote, integrations),
        ):
            if len(entries) != len(keys):
                raise ValueError("duplicate registry entry")
        tool_keys = {(item.tenant, item.name) for item in self.tools}
        for principal in self.principals:
            if any((principal.tenant, name) not in tool_keys for name in principal.tools):
                raise ValueError("scope refers to an unknown tool in the caller's tenant")
        for tool in self.tools:
            if tool.kind == "local" and tool.name != "core__status":
                raise ValueError("unknown local implementation")
            if tool.kind != "local" and (tool.kind, tool.tenant, tool.integration) not in integrations:
                raise ValueError("unknown integration for the tool's tenant")
        return self
