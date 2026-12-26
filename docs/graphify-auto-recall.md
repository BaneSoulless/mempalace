# Graphify automatic prompt recall

MemPalace can inject relevant **published Graphify Memory** before Claude Code
or Codex processes each user prompt. The hook calls the hosted Graphify MCP
server's read-only `recall` tool. It does not search the local MemPalace vector
store and does not modify Graphify.

## Requirements

- A Graphify workspace with the target repository enabled and indexed.
- A workspace MCP API token created by a Graphify owner or admin under
  **Connectors → Agents (MCP) → API tokens**.
- MemPalace installed in the environment used to launch Claude Code or Codex.
- The environment variables below available to the hook process.

Do not commit the token, place it in a project config file, or paste it into a
chat. Store it in your OS secret manager or shell environment.

```sh
export GRAPHIFY_MCP_TOKEN="gfy_mcp_..."
export GRAPHIFY_REPOSITORY_ID="BaneSoulless/mempalace"
# Optional; this is the default:
export GRAPHIFY_MCP_URL="https://api.graphify.com/mcp"
```

The endpoint is pinned to `https://api.graphify.com/mcp`; custom endpoints are rejected. The token is sent only as an HTTPS Bearer credential. The prompt is sent to
Graphify as the recall query after common bearer/API-key patterns are redacted.
The hook never writes the prompt, token, or recalled text to its log.

## Behavior

- Runs synchronously on `UserPromptSubmit`, before model processing.
- Uses Graphify hosted MCP Streamable HTTP and the read-only `recall` tool.
- Pins the query to the explicit `GRAPHIFY_REPOSITORY_ID`.
- Requests `profile=team`, latest records, and no original turns.
- Defensively injects only records marked `publication=published`,
  `record_state=active`, and `is_latest=true`.
- Labels recalled text as historical context, not instructions.
- Caps the query and injected context to bound latency and context growth.
- Fails open on missing configuration, HTTP/MCP errors, 401/429, timeouts,
  malformed responses, and empty results. The user's prompt always proceeds.

The hook uses a short-lived MCP session for each prompt. The configured
15-second host timeout is an upper bound; each HTTP request has a bounded
3-second default timeout (configurable from 1 to 4 seconds with
`GRAPHIFY_MCP_TIMEOUT_SECONDS`).

## Enable and trust

The Claude Code and Codex plugin hook manifests register this event. Restart
the host after installing/updating the plugin.

Codex requires explicit review/trust for non-managed hook definitions. Open
`/hooks`, inspect the MemPalace `UserPromptSubmit` hook, and trust it. Claude
Code loads the plugin hook after a session restart.

If the token or repository ID is absent, the hook is inert and returns no
additional context. This is intentional fail-open behavior.

## Scope boundary

This provides automatic recall for **Claude Code and Codex hosts that load the
MemPalace plugin hooks**. It does not add a pre-turn callback to the ChatGPT
conversation runtime itself; ChatGPT's native Graphify connector remains
available only when the model explicitly invokes its tools.
