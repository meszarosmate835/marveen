"""Create a fresh credential-free integration registry and local caller tokens."""

import argparse
import os
from pathlib import Path
import secrets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--container", action="store_true", help="render container paths")
    args = parser.parse_args()

    runtime = args.runtime.resolve()
    os.umask(0o077)
    runtime.mkdir()
    config = runtime / "config"
    config.mkdir()
    (runtime / "data").mkdir()
    registry = Path(__file__).with_name("example-registry.json").read_text()
    if not args.container:
        registry = registry.replace('"/config/', f'"{config}/')
        registry = registry.replace('"/data/', f'"{runtime / "data"}/')
    (config / "registry.json").write_text(registry)
    for name in ("developer", "operator"):
        (config / f"{name}.token").write_text(secrets.token_urlsafe(32) + "\n")


if __name__ == "__main__":
    main()
