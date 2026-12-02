import argparse
from getpass import getpass
import json
import os
from pathlib import Path
from secrets import token_urlsafe

from .adapters import read_secret
from .billingo import registry_entries
from .config import Principal, Settings
from .console_auth import ConsoleAuth
from .openapi import propose


def main():
    parser = argparse.ArgumentParser(description="Marveen MCP coordinator utilities")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("propose-openapi", help="print disabled proposals from a local JSON file")
    importer.add_argument("spec", type=Path)
    importer.add_argument("--tenant", required=True)
    importer.add_argument("--integration", required=True)
    importer.add_argument("--select", nargs=2, metavar=("PATH", "TOOL"), action="append", required=True)
    billingo = commands.add_parser("propose-billingo", help="print disabled Billingo read registry entries")
    billingo.add_argument("--tenant", required=True)
    billingo.add_argument("--secret-file", type=Path, required=True)
    standalone = commands.add_parser("init-billingo", help="initialize a standalone read-only Billingo MCP instance")
    standalone.add_argument("directory", type=Path)
    standalone.add_argument("--tenant", required=True)
    standalone.add_argument("--secret-file", type=Path, required=True)
    commands.add_parser("configure-admin", help="set or change the coordinator administrator password")
    args = parser.parse_args()
    if args.command == "configure-admin":
        try:
            settings = Settings.model_validate_json(Path(os.environ["MARVEEN_COORDINATOR_CONFIG"]).read_bytes())
            tenant = os.environ["MARVEEN_ADMIN_TENANT"]
            auth = ConsoleAuth(settings.audit_db.with_name("console-auth.sqlite"), tenant)
            current = getpass("Current password for admin: ")
            new = getpass("New password: ")
            if getpass("Confirm new password: ") != new:
                raise ValueError("passwords do not match")
            auth.change_password(current, new)
        except (KeyError, OSError, ValueError) as error:
            parser.error(str(error))
        print("Password saved for admin.")
        return
    if args.command == "init-billingo":
        try:
            print(init_billingo(args.directory, args.tenant, args.secret_file))
        except (OSError, ValueError) as error:
            parser.error(str(error))
        return
    if args.command == "propose-billingo":
        try:
            if not args.secret_file.is_absolute():
                raise ValueError("the credential mount path must be absolute")
            integration, tools = registry_entries(args.tenant, args.secret_file)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps({
            "rest": [integration.model_dump(mode="json")],
            "tools": [tool.model_dump(mode="json") for tool in tools],
        }, indent=2))
        return
    if args.spec.stat().st_size > 4 * 1024 * 1024:
        parser.error("OpenAPI specification exceeds 4 MiB")
    try:
        selections = dict(args.select)
        if len(selections) != len(args.select):
            raise ValueError("duplicate path selection")
        results = propose(json.loads(args.spec.read_bytes()), tenant=args.tenant,
                          integration=args.integration, selections=selections)
    except (ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    print(json.dumps([tool.model_dump() for tool in results], indent=2))


def init_billingo(directory: Path, tenant: str, secret_file: Path) -> Path:
    if not secret_file.is_absolute():
        raise ValueError("the credential file path must be absolute")
    read_secret(secret_file)
    integration, proposals = registry_entries(tenant, secret_file)
    tools = tuple(tool.model_copy(update={"enabled": True}) for tool in proposals)
    root = directory.resolve()
    token_file = root / "client.token"
    registry_file = root / "registry.json"
    settings = Settings(
        principals=(Principal(id="billingo_client", role="agent", tenant=tenant, token_file=token_file,
                              tools=tuple(tool.name for tool in tools)),),
        tools=tools, rest=(integration,), audit_db=root / "audit.sqlite",
    )
    root.mkdir(mode=0o700)
    token_file.write_text(token_urlsafe(32) + "\n", encoding="utf-8")
    token_file.chmod(0o600)
    registry_file.write_text(settings.model_dump_json(indent=2) + "\n", encoding="utf-8")
    registry_file.chmod(0o600)
    return registry_file


if __name__ == "__main__":
    main()
