"""Generate isolated staging configurations for the pinned Hermes release."""

import argparse
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit

FLEET = Path(__file__).with_name("fleet.json")
PROVIDERS = ("openai-codex", "custom:mistral")
COORDINATOR_TOKEN = "Bearer " + "$" + "{MARVEEN_MCP_TOKEN}"


def render(root: Path, models: dict[str, str], mcp_url: str, finance: str, mcp_profiles: set[str]):
    fleet = json.loads(FLEET.read_text())
    if not mcp_profiles <= fleet.keys() or finance not in PROVIDERS:
        raise ValueError("unrecognized profile or provider")
    url = urlsplit(mcp_url)
    secure_host = url.scheme == "https" and url.hostname
    local_host = url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")
    if (not (secure_host or local_host) or url.username or url.password or url.path != "/mcp"
            or url.query or url.fragment):
        raise ValueError("MCP endpoint must be HTTPS or loopback HTTP and end in /mcp")
    if set(models) != set(PROVIDERS) or any(
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}", model) for model in models.values()
    ):
        raise ValueError("supply one confirmed model identifier per provider")

    root.mkdir(mode=0o700)
    for name, (provider, persona) in fleet.items():
        if name == "finance":
            provider = finance
        profile = root / "profiles" / name
        workspace = root / "workspaces" / name
        profile.mkdir(mode=0o700, parents=True)
        workspace.mkdir(mode=0o700, parents=True)
        toolsets = ["marveen"] if name in mcp_profiles else ["no_mcp"]
        config = {
            "model": {"provider": provider, "default": models[provider]},
            "fallback_providers": [],
            "delegation": {"fallback_providers": []},
            "terminal": {"cwd": str(workspace)},
            "platform_toolsets": {surface: list(toolsets) for surface in ("cli", "api_server")},
            "agent": {"disabled_toolsets": [
                "terminal", "file", "browser", "web", "delegate", "cronjob", "execute_code",
            ]},
        }
        if provider == "custom:mistral":
            config["providers"] = {"mistral": {
                "api": "https://api.mistral.ai/v1",
                "key_env": "MISTRAL_API_KEY",
                "transport": "chat_completions",
                "default_model": models[provider],
                "discover_models": True,
            }}
        if name in mcp_profiles:
            config["mcp_servers"] = {"marveen": {
                "url": mcp_url,
                "headers": {"Authorization": COORDINATOR_TOKEN},
                "skip_preflight": True,
                "tools": {"resources": False, "prompts": False},
            }}
        (profile / "config.yaml").write_text(json.dumps(config, indent=2) + "\n")
        (profile / "SOUL.md").write_text(
            f"# {name.replace('_', ' ').title()}\n\n{persona}\n\n"
            "Use only approved work items and tools. Protect credentials and private records.\n"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--codex-model", required=True)
    parser.add_argument("--mistral-model", required=True)
    parser.add_argument("--mcp-url", default="http://127.0.0.1:8765/mcp")
    parser.add_argument("--enable-mcp", action="append", default=[])
    parser.add_argument("--finance-provider", choices=PROVIDERS, default="openai-codex")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        render(args.root.resolve(), {"openai-codex": args.codex_model, "custom:mistral": args.mistral_model},
               args.mcp_url, args.finance_provider, set(args.enable_mcp))
    except (ValueError, FileExistsError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
