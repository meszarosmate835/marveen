"""Read-only Google Drive access within one explicitly shared folder."""

import json
import re
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
import httpx
import jwt

from .adapters import AdapterError
from .config import ToolConfig

TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_URL = "https://www.googleapis.com/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.readonly"
WRITE_SCOPE = "https://www.googleapis.com/auth/drive"
CLIENT_ID = re.compile(r"[A-Za-z0-9._-]{1,250}\.apps\.googleusercontent\.com")
FILE_ID = r"^[A-Za-z0-9_-]{1,128}$"
FIELDS = "id,name,mimeType,parents,trashed,modifiedTime,size,webViewLink"
DOCS_TYPE = "application/vnd.google-apps.document"
MAX_TEXT_BYTES = 48 * 1024


def prepare_connection(credentials: str, folder: str) -> str:
    if not re.fullmatch(FILE_ID, folder):
        raise ValueError("Enter the Google Drive folder ID.")
    try:
        account = json.loads(credentials)
        if account["type"] == "authorized_user":
            return json.dumps({"folder": folder, **authorized_user_fields(account)}, separators=(",", ":"))
        if account["type"] != "service_account":
            raise ValueError
        email = account["client_email"]
        key = account["private_key"]
        if not re.fullmatch(r"[a-z0-9._-]+@[a-z0-9.-]+\.iam\.gserviceaccount\.com", email):
            raise ValueError
        private_key = serialization.load_pem_private_key(key.encode("ascii"), password=None)
        if not isinstance(private_key, RSAPrivateKey) or private_key.key_size < 2048:
            raise ValueError
    except (AttributeError, KeyError, TypeError, UnicodeError, ValueError):
        raise ValueError("Enter a valid Google service account or Marveen OAuth JSON file.") from None
    return json.dumps({"folder": folder, "email": email, "key": key}, separators=(",", ":"))


def google_drive_tools(tenant: str) -> dict[str, ToolConfig]:
    identifier = {"type": "string", "pattern": FILE_ID}
    definitions = (
        ("list_files", "List files directly inside the configured Google Drive folder.",
         {"page_size": {"type": "integer", "minimum": 1, "maximum": 50},
          "page_token": {"type": "string", "minLength": 1, "maxLength": 1024}},
         [], {"files": {"type": "array", "items": {"type": "object"}}, "nextPageToken": {"type": "string"}},
         ["files"]),
        ("get_file", "Read metadata for a file directly inside the configured folder.",
         {"file_id": identifier}, ["file_id"], {"id": identifier}, ["id"]),
        ("read_text", "Read a Google Doc or UTF-8 text file directly inside the configured folder.",
         {"file_id": identifier}, ["file_id"], {"text": {"type": "string"}}, ["text"]),
    )
    tools = {}
    for operation, description, properties, required, output_properties, output_required in definitions:
        tool = ToolConfig(
            integration="google_drive", kind="google_drive", name=f"google_drive__{operation}",
            description=description, tenant=tenant, risk="L1", enabled=True, timeout=15,
            input_schema={"type": "object", "properties": properties, "required": required,
                          "additionalProperties": False},
            output_schema={"type": "object", "properties": output_properties, "required": output_required},
        )
        tools[tool.name] = tool
    return tools


def authorized_user_fields(account: dict) -> dict:
    client_id = account["client_id"]
    client_secret = account["client_secret"]
    refresh_token = account["refresh_token"]
    if not CLIENT_ID.fullmatch(client_id):
        raise ValueError("Invalid Google OAuth client ID")
    for value in (client_secret, refresh_token):
        if not isinstance(value, str) or not re.fullmatch(r"[!-~]{1,2048}", value):
            raise ValueError("Invalid Google OAuth credential")
    return {"mode": "authorized_user", "client_id": client_id,
            "client_secret": client_secret, "refresh_token": refresh_token}


async def access_token(client: httpx.AsyncClient, connection: dict, *, write: bool = False) -> str:
    if connection.get("mode") == "authorized_user":
        form = {"grant_type": "refresh_token", **{
            name: connection[name] for name in ("client_id", "client_secret", "refresh_token")
        }}
    else:
        now = int(time.time())
        assertion = jwt.encode({
            "iss": connection["email"], "scope": WRITE_SCOPE if write else SCOPE,
            "aud": TOKEN_URL, "iat": now, "exp": now + 300,
        }, connection["key"], algorithm="RS256")
        form = {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}
    response = await client.post(TOKEN_URL, data=form)
    response.raise_for_status()
    payload = response.json()
    scope = payload.get("scope")
    if write and scope and WRITE_SCOPE not in scope.split():
        raise AdapterError("The Google OAuth authorization does not include Drive write access.")
    token = payload.get("access_token")
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,4096}=*", token):
        raise AdapterError("Google did not return an access token")
    return token


async def drive_call(tool: ToolConfig, args: dict, secret: str) -> dict:
    connection = json.loads(secret)
    folder = connection["folder"]
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10.0) as client:
        headers = {
            "Authorization": f"Bearer {await access_token(client, connection)}",
            "Accept-Encoding": "identity",
        }
        if tool.name == "google_drive__list_files":
            params = {
                "q": f"'{folder}' in parents and trashed = false",
                "fields": f"nextPageToken,files({FIELDS})",
                "pageSize": args.get("page_size", 25), "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if "page_token" in args:
                params["pageToken"] = args["page_token"]
            response = await client.get(DRIVE_URL, params=params, headers=headers)
            response.raise_for_status()
            output = response.json()
            output["files"] = [
                file for file in output["files"] if folder in file.get("parents", []) and not file.get("trashed")
            ]
            return output

        url = f"{DRIVE_URL}/{args['file_id']}"
        response = await client.get(url, params={"fields": FIELDS, "supportsAllDrives": "true"}, headers=headers)
        response.raise_for_status()
        file = response.json()
        if folder not in file.get("parents", []) or file.get("trashed"):
            raise AdapterError("File is outside the configured Google Drive folder")
        if tool.name == "google_drive__get_file":
            return file
        mime_type = file.get("mimeType", "")
        if mime_type == DOCS_TYPE:
            url += "/export"
            params = {"mimeType": "text/plain"}
        elif mime_type.startswith("text/"):
            params = {"alt": "media", "supportsAllDrives": "true"}
        else:
            raise AdapterError("This Google Drive file type cannot be read as text")
        body = bytearray()
        async with client.stream("GET", url, params=params, headers=headers) as content:
            content.raise_for_status()
            if content.headers.get("content-encoding", "identity").lower() != "identity":
                raise AdapterError("Unsupported Google Drive content encoding")
            async for chunk in content.aiter_raw(chunk_size=4096):
                if len(body) + len(chunk) > MAX_TEXT_BYTES:
                    raise AdapterError("Google Drive text exceeds the response limit")
                body.extend(chunk)
        return {"text": body.decode("utf-8")}
