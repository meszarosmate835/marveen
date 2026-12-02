# Hermes providers and profiles

Use the pinned Hermes release with the profile generator. Supply one verified model identifier for each provider.

```sh
python3 hermes/render_profiles.py /absolute/path/to/new-staging-home \
  --codex-model "$CODEX_MODEL" --mistral-model "$MISTRAL_MODEL" --enable-mcp developer
```

The provider is selected per role. Finance defaults to Codex and accepts an explicit provider override. Set `HERMES_HOME` to an individual generated profile directory for staging commands. Use independent profile secret stores and never duplicate rotating OAuth refresh tokens between installations. Use `hermes auth add openai-codex` for official device authorization, or add `--browser` for the supported browser flow. Supply `MISTRAL_API_KEY` through the selected profile's private secret scope. The custom provider uses `https://api.mistral.ai/v1` with Hermes model discovery enabled. Confirm model entitlement in the authorized account before running inference.

For the generated development profile, place its scoped coordinator bearer token in its private `.env` as `MARVEEN_MCP_TOKEN` and run `hermes mcp test marveen`. Generated profiles disable automatic cross-provider fallback. Separate processes, credential stores and operating-system identities or containers are required for an enforced isolation boundary.

- [Hermes provider configuration and Codex authentication](https://hermes-agent.nousresearch.com/docs/integrations/providers)
- [Hermes profiles](https://hermes-agent.nousresearch.com/docs/user-guide/profiles)

List the models available to the Mistral key and select a tool-capable chat model:

```sh
python3 hermes/mistral_models.py --key-file /path/to/private/mistral.token \
  --require completion_chat --require function_calling
```

The catalog request uses the official Mistral API and lists capabilities for the authenticated account. OCR, embedding, vision and transcription have separate capability flags. A compatible catalog entry still requires an authorized inference test.

- [Mistral model discovery API](https://docs.mistral.ai/api/endpoint/models)
