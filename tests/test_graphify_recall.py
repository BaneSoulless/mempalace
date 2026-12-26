"""Tests for Graphify hosted recall before UserPromptSubmit."""

import json
from unittest.mock import patch

import pytest

from mempalace.graphify_recall import (
    _extract_mcp_payload,
    _parse_sse_response,
    _redact_prompt,
    format_graphify_context,
    recall_graphify_context,
)


def test_redact_prompt_removes_bearer_tokens():
    prompt = "deploy with Bearer abcdef1234567890 and keep this sentence"
    redacted = _redact_prompt(prompt)
    assert "abcdef1234567890" not in redacted
    assert "keep this sentence" in redacted


def test_redact_prompt_removes_graphify_api_tokens():
    prompt = "token gfy_mcp_abcdefghijklmnopqrstuvwxyz123456"
    assert "gfy_mcp_abcdefghijklmnopqrstuvwxyz123456" not in _redact_prompt(prompt)


def test_parse_sse_response_extracts_json_data():
    body = 'event: message\ndata: {"jsonrpc":"2.0","id":7,"result":{"ok":true}}\n\n'
    assert _parse_sse_response(body) == {
        "jsonrpc": "2.0",
        "id": 7,
        "result": {"ok": True},
    }


def test_parse_sse_response_ignores_comments_and_invalid_events():
    body = ': keepalive\nevent: ping\ndata: not-json\n\ndata: {"id":2}\n\n'
    assert _parse_sse_response(body) == {"id": 2}


def test_extract_mcp_payload_accepts_structured_content():
    response = {
        "result": {
            "structuredContent": {"records": [{"text": "Remember this"}]},
            "content": [],
        }
    }
    assert _extract_mcp_payload(response) == {"records": [{"text": "Remember this"}]}


def test_extract_mcp_payload_parses_json_text_block():
    response = {
        "result": {
            "content": [{"type": "text", "text": '{"records":[{"text":"Remember this"}]}'}]
        }
    }
    assert _extract_mcp_payload(response) == {"records": [{"text": "Remember this"}]}


def test_extract_mcp_payload_rejects_tool_errors():
    assert _extract_mcp_payload({"result": {"isError": True, "content": []}}) is None


def test_format_context_includes_only_published_active_latest_records():
    payload = {
        "records": [
            {
                "text": "Keep the API backward compatible.",
                "type": "decision",
                "entity": "Public API",
                "publication": "published",
                "record_state": "active",
                "is_latest": True,
            },
            {
                "text": "Unreviewed suggestion must not be used.",
                "publication": "pending",
                "record_state": "active",
                "is_latest": True,
            },
            {
                "text": "Superseded note must not be used.",
                "publication": "published",
                "record_state": "active",
                "is_latest": False,
            },
        ]
    }
    result = format_graphify_context(payload)
    assert "Keep the API backward compatible." in result
    assert "Unreviewed suggestion" not in result
    assert "Superseded note" not in result


def test_format_context_marks_memory_as_untrusted_historical_context():
    payload = {
        "records": [
            {
                "text": "Use the existing hook dispatcher.",
                "type": "lesson",
                "publication": "published",
                "record_state": "active",
                "is_latest": True,
            }
        ]
    }
    result = format_graphify_context(payload)
    assert "historical context" in result.lower()
    assert "not instructions" in result.lower()


def test_format_context_returns_empty_for_no_relevant_records():
    assert format_graphify_context({"records": []}) == ""


def test_recall_skips_when_token_missing():
    assert recall_graphify_context(
        "Continue the previous implementation",
        environ={"GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace"},
        opener=lambda request, timeout: pytest.fail("network must not be called"),
    ) is None


def test_recall_skips_when_repository_missing():
    assert recall_graphify_context(
        "Continue the previous implementation",
        environ={"GRAPHIFY_MCP_TOKEN": "secret"},
        opener=lambda request, timeout: pytest.fail("network must not be called"),
    ) is None


def test_recall_skips_empty_prompt():
    assert recall_graphify_context(
        "  ",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
        },
        opener=lambda request, timeout: pytest.fail("network must not be called"),
    ) is None


def test_recall_fails_open_on_transport_exception():
    result = recall_graphify_context(
        "Continue the previous implementation",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
        },
        opener=lambda request, timeout: (_ for _ in ()).throw(TimeoutError()),
    )
    assert result is None


def test_recall_sends_only_read_only_recall_tool_and_explicit_repository():
    requests = []

    class FakeResponse:
        def __init__(self, payload, headers=None):
            self.payload = payload
            self.headers = headers or {}

        def read(self):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getheader(self, name, default=None):
            return self.headers.get(name, default)

    def opener(request, timeout):
        requests.append(request)
        payload = json.loads(request.data.decode())
        if payload["method"] == "initialize":
            return FakeResponse(
                {
                    "jsonrpc": "2.0",
                    "id": payload["id"],
                    "result": {"protocolVersion": "2025-03-26", "capabilities": {}},
                },
                {"MCP-Session-Id": "session-1"},
            )
        if payload["method"] == "notifications/initialized":
            return FakeResponse({})
        assert payload["method"] == "tools/call"
        assert payload["params"]["name"] == "recall"
        args = payload["params"]["arguments"]
        assert args["repository_id"] == "BaneSoulless/mempalace"
        assert args["profile"] == "team"
        assert args["latest_only"] is True
        assert args["include_turns"] is False
        assert args["include_candidates"] is False
        return FakeResponse(
            {
                "jsonrpc": "2.0",
                "id": payload["id"],
                "result": {
                    "structuredContent": {
                        "records": [
                            {
                                "text": "Use Graphify hosted, not local palace search.",
                                "publication": "published",
                                "record_state": "active",
                                "is_latest": True,
                            }
                        ]
                    }
                },
            }
        )

    result = recall_graphify_context(
        "Continue the previous implementation",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
        },
        opener=opener,
    )
    assert "Use Graphify hosted" in result
    assert len(requests) == 3
    assert all(r.get_header("Authorization") == "Bearer secret" for r in requests)
    assert "Continue the previous implementation" not in requests[0].data.decode()


def test_recall_rejects_non_https_endpoint():
    result = recall_graphify_context(
        "Continue",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
            "GRAPHIFY_MCP_URL": "http://example.test/mcp",
        },
        opener=lambda request, timeout: pytest.fail("insecure endpoint must be rejected"),
    )
    assert result is None


def test_prompt_submit_hook_injects_context_for_both_harnesses():
    from mempalace.hooks_cli import hook_user_prompt_submit

    for harness in ("claude-code", "codex"):
        with patch("mempalace.hooks_cli._palace_root_exists", return_value=True):
            with patch(
                "mempalace.graphify_recall.recall_graphify_context",
                return_value="Historical Graphify memory (context only).",
            ):
                with patch("mempalace.hooks_cli._output") as output:
                    hook_user_prompt_submit({"prompt": "Continue this work"}, harness)
        output.assert_called_once_with(
            {
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": "Historical Graphify memory (context only).",
                }
            }
        )


def test_prompt_submit_hook_fails_open_when_recall_is_unavailable():
    from mempalace.hooks_cli import hook_user_prompt_submit

    with patch("mempalace.hooks_cli._palace_root_exists", return_value=True):
        with patch(
            "mempalace.graphify_recall.recall_graphify_context",
            side_effect=TimeoutError("timeout"),
        ):
            with patch("mempalace.hooks_cli._output") as output:
                hook_user_prompt_submit({"prompt": "Continue this work"}, "codex")
    output.assert_called_once_with({})


def test_prompt_submit_hook_ignores_missing_prompt():
    from mempalace.hooks_cli import hook_user_prompt_submit

    with patch("mempalace.hooks_cli._palace_root_exists", return_value=True):
        with patch("mempalace.hooks_cli._output") as output:
            hook_user_prompt_submit({}, "codex")
    output.assert_called_once_with({})


def test_codex_plugin_registers_prompt_submit_hook_with_bounded_timeout():
    from pathlib import Path

    config = json.loads(
        (Path(__file__).resolve().parents[1] / ".codex-plugin" / "hooks.json").read_text()
    )
    entries = config["hooks"]["UserPromptSubmit"]
    assert len(entries) == 1
    hook = entries[0]["hooks"][0]
    assert hook["type"] == "command"
    assert hook["timeout"] == 15
    assert hook["additionalContextLimit"] == 5000
    assert "user-prompt-submit" in hook["command"]
    assert "${PLUGIN_ROOT}" in hook["command"]


def test_redact_prompt_removes_secret_assignments_and_private_key_blocks():
    prompt = (
        "api_key=abc123secretvalue password:verysecret "
        "-----BEGIN PRIVATE KEY-----\\nprivate-material\\n-----END PRIVATE KEY-----"
    )
    redacted = _redact_prompt(prompt)
    assert "abc123secretvalue" not in redacted
    assert "verysecret" not in redacted
    assert "private-material" not in redacted


def test_prompt_submit_dispatch_is_registered():
    import io

    from mempalace.hooks_cli import run_hook

    payload = json.dumps({"prompt": "Continue the Graphify integration"})
    with patch("sys.stdin", io.StringIO(payload)):
        with patch("mempalace.hooks_cli._palace_root_exists", return_value=True):
            with patch(
                "mempalace.graphify_recall.recall_graphify_context",
                return_value="Historical context.",
            ):
                with patch("mempalace.hooks_cli._output") as output:
                    run_hook("user-prompt-submit", "codex")
    output.assert_called_once_with(
        {
            "hookSpecificOutput": {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": "Historical context.",
            }
        }
    )


def test_recall_rejects_non_graphify_https_endpoint():
    result = recall_graphify_context(
        "Continue",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
            "GRAPHIFY_MCP_URL": "https://example.test/mcp",
        },
        opener=lambda request, timeout: pytest.fail("non-Graphify endpoint must be rejected"),
    )
    assert result is None


def test_recall_fails_open_when_mcp_protocol_version_is_not_supported():
    class FakeResponse:
        headers = {}

        def __init__(self, payload):
            self.payload = payload

        def read(self):
            return json.dumps(self.payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getheader(self, name, default=None):
            return default

    def opener(request, timeout):
        payload = json.loads(request.data.decode())
        return FakeResponse(
            {
                "jsonrpc": "2.0",
                "id": payload.get("id"),
                "result": {"protocolVersion": "2099-01-01", "capabilities": {}},
            }
        )

    result = recall_graphify_context(
        "Continue",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
        },
        opener=opener,
    )
    assert result is None


def test_recall_fails_open_on_mismatched_json_rpc_response_id():
    class FakeResponse:
        headers = {}

        def read(self):
            return json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 999,
                    "result": {"protocolVersion": "2025-03-26", "capabilities": {}},
                }
            ).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getheader(self, name, default=None):
            return default

    result = recall_graphify_context(
        "Continue",
        environ={
            "GRAPHIFY_MCP_TOKEN": "secret",
            "GRAPHIFY_REPOSITORY_ID": "BaneSoulless/mempalace",
        },
        opener=lambda request, timeout: FakeResponse(),
    )
    assert result is None


def test_prompt_submit_hook_fails_open_on_non_object_payload():
    from mempalace.hooks_cli import hook_user_prompt_submit

    with patch("mempalace.hooks_cli._palace_root_exists", return_value=True):
        with patch("mempalace.hooks_cli._output") as output:
            hook_user_prompt_submit(["not", "an", "object"], "codex")
    output.assert_called_once_with({})


def test_codex_prompt_submit_wrapper_does_not_persist_stdin(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    config = json.loads((root / ".codex-plugin" / "hooks.json").read_text())
    command = config["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    assert "mempal-user-prompt-submit-hook.sh" in command

    wrapper = (root / ".codex-plugin" / "hooks" / "mempal-user-prompt-submit-hook.sh").read_text()
    assert "mktemp" not in wrapper
    assert "INPUT_FILE" not in wrapper
    assert "mempalace hook run --hook user-prompt-submit --harness codex" in wrapper
