"""Tests for mcp_server/server.py, the DataHub's MCP server.

Most tests connect the SDK's own Client to the server in-process, so they
exercise the real protocol without a network or database: query functions
are replaced where a tool would reach the database.
"""

import asyncio
from dataclasses import replace

import pytest
from mcp import Client
from mcp.shared.exceptions import MCPError
from mcp_types.jsonrpc import INVALID_PARAMS
from starlette.testclient import TestClient

import config
from db import datahub_tools
from mcp_server import server


def _with_client(action):
    """Run `await action(client)` against an in-process server; return it."""

    async def run():
        async with Client(server.build_server()) as client:
            return await action(client)

    return asyncio.run(run())


def _replace_tool(monkeypatch, name, function):
    """Make the named tool run `function` instead of its query."""
    spec = datahub_tools.TOOLS_BY_NAME[name]
    monkeypatch.setitem(
        datahub_tools.TOOLS_BY_NAME, name, replace(spec, function=function)
    )


def test_server_describes_itself_and_sends_the_data_guide():
    """Clients see the DataHub's name, release and the shared guidance."""

    async def info(client):
        return client.server_info, client.instructions

    server_info, instructions = _with_client(info)
    assert server_info.name == server.SERVER_NAME
    assert server_info.version == config.VERSION
    assert datahub_tools.DATA_GUIDE in instructions


def test_tools_are_the_shared_definitions_and_read_only():
    """The server offers every shared tool with its own schema, read-only."""

    async def tools(client):
        return (await client.list_tools()).tools

    listed = _with_client(tools)
    assert [tool.name for tool in listed] == [
        spec.name for spec in datahub_tools.TOOL_SPECS
    ]
    for tool, spec in zip(listed, datahub_tools.TOOL_SPECS):
        assert tool.input_schema == spec.input_schema
        assert tool.description == spec.description
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False


def test_tool_result_is_text_and_structured(monkeypatch):
    """A result comes back as JSON text and as structured content."""
    _replace_tool(
        monkeypatch,
        "list_field_values",
        lambda field: {"field": field, "values": [{"value": "female", "samples": 6}]},
    )

    async def call(client):
        return await client.call_tool("list_field_values", {"field": "sex"})

    result = _with_client(call)
    assert result.is_error is False
    assert result.structured_content == {
        "field": "sex",
        "values": [{"value": "female", "samples": 6}],
    }
    assert '"female"' in result.content[0].text


def test_analysis_links_are_full_urls_to_the_site(monkeypatch):
    """Other AI tools need an absolute link; DATAHUB_SITE_URL can change it."""

    async def link(client):
        return await client.call_tool(
            "analysis_link", {"datasets": ["prjna1"], "genes": ["Pkd1"]}
        )

    monkeypatch.delenv("DATAHUB_SITE_URL", raising=False)
    result = _with_client(link)
    assert result.structured_content == {
        "url": f"{config.SITE_URL}/analysis?gene=Pkd1&datasets=PRJNA1"
    }
    monkeypatch.setenv("DATAHUB_SITE_URL", "http://localhost:8050/")
    result = _with_client(link)
    assert result.structured_content["url"].startswith(
        "http://localhost:8050/analysis?"
    )


def test_bad_arguments_are_an_error_result():
    """Schema errors reach the model as an error result it can act on."""

    async def call(client):
        return await client.call_tool("list_field_values", {"field": "fastq_ftp"})

    result = _with_client(call)
    assert result.is_error is True
    assert "Invalid arguments for list_field_values" in result.content[0].text


def test_unexpected_failure_is_reported_without_details(monkeypatch):
    """A database outage doesn't crash the server or leak its message."""

    def broken(**_arguments):
        raise RuntimeError("connection to server at 10.0.0.1 failed")

    _replace_tool(monkeypatch, "find_datasets", broken)

    async def call(client):
        return await client.call_tool("find_datasets", {})

    result = _with_client(call)
    assert result.is_error is True
    assert result.structured_content == {"error": server.TOOL_FAILED_MESSAGE}
    assert "10.0.0.1" not in result.content[0].text


def test_resources_list_and_read_the_site_text():
    """Reference text is the same Markdown the website shows."""

    async def resources(client):
        listed = (await client.list_resources()).resources
        read = await client.read_resource("datahub://about/missing-values")
        return listed, read

    listed, read = _with_client(resources)
    assert [str(item.uri) for item in listed] == [
        uri for uri, *_ in server.RESOURCE_FILES
    ]
    assert all(item.mime_type == "text/markdown" for item in listed)
    text = (server.CONTENT_DIR / "about" / "missing-values.md").read_text(
        encoding="utf-8"
    )
    assert read.contents[0].text == text


def test_resource_templates_list_is_empty_not_an_error():
    """MCP Inspector asks for templates; the answer is an empty list."""

    async def templates(client):
        return await client.list_resource_templates()

    assert _with_client(templates).resource_templates == []


def test_every_resource_file_exists():
    """A renamed content file would otherwise only fail when a client reads it."""
    for path in server._RESOURCE_PATHS.values():
        assert path.is_file(), path


def test_unknown_resource_is_an_invalid_request():
    """Asking for a resource that doesn't exist is the caller's error."""

    async def read(client):
        # Caught here: outside the client's task group it would arrive
        # wrapped in an ExceptionGroup.
        with pytest.raises(MCPError) as raised:
            await client.read_resource("datahub://nothing")
        return raised.value

    error = _with_client(read)
    assert error.error.code == INVALID_PARAMS
    assert "Unknown resource" in error.error.message


# --- HTTP endpoint -----------------------------------------------------------


def test_allowed_hosts_turn_on_host_and_origin_checks(monkeypatch):
    """With MCP_ALLOWED_HOSTS, only those hosts (and localhost) are accepted."""
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "datahub-mcp.example.org, other.org")
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://app.example.org")
    settings = server.transport_security("0.0.0.0")  # nosec B104
    assert settings is not None and settings.enable_dns_rebinding_protection
    assert settings.allowed_hosts[:2] == ["datahub-mcp.example.org", "other.org"]
    assert "https://app.example.org" in settings.allowed_origins


def test_localhost_uses_the_sdks_checks_and_public_hosts_warn(monkeypatch, caplog):
    """No list: localhost keeps the SDK's checks; a public address warns."""
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    assert server.transport_security("127.0.0.1") is None
    settings = server.transport_security("0.0.0.0")  # nosec B104
    assert settings is not None and not settings.enable_dns_rebinding_protection
    assert "MCP_ALLOWED_HOSTS is not set" in caplog.text


def test_health_check_and_host_check_over_http(monkeypatch):
    """The app answers /health, and refuses a Host it wasn't given."""
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "datahub-mcp.example.org")
    with TestClient(server.build_app("0.0.0.0")) as http:  # nosec B104
        assert http.get("/health").text == "ok"
        refused = http.post(
            server.MCP_PATH,
            json={},
            headers={
                "Host": "evil.example",
                "Accept": "application/json, text/event-stream",
            },
        )
        assert refused.status_code == 421
