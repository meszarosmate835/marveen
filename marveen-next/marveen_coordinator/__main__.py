import argparse
import json
from pathlib import Path

from .openapi import propose


def main():
    parser = argparse.ArgumentParser(description="Marveen MCP coordinator utilities")
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("propose-openapi", help="print disabled proposals from a local JSON file")
    importer.add_argument("spec", type=Path)
    importer.add_argument("--tenant", required=True)
    importer.add_argument("--integration", required=True)
    importer.add_argument("--select", nargs=2, metavar=("PATH", "TOOL"), action="append", required=True)
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
