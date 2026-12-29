"""
The DataHub's MCP server: the read-only data tools in db/datahub_tools.py,
served over the Model Context Protocol's Streamable HTTP transport.

Any MCP client can connect by URL (e.g. http://localhost:8000/mcp) and use
the same tools the website's data chat uses: list_field_values,
find_datasets, describe_dataset, gene_expression_summary and analysis_link.
The server also offers read-only reference text (the dataset table and the
About page's methods, missing-value and limitation sections) as resources,
and sends datahub_tools.DATA_GUIDE as its instructions, since other AI tools
never see the website's system prompt.

It uses the SDK's low-level Server so the tools keep their hand-written
JSON Schemas (enums, descriptions) from datahub_tools; the higher-level
MCPServer would rebuild schemas from the Python signatures instead.

Run locally: `python -m mcp_server` (see main). In production:
`uvicorn mcp_server.server:app --host 0.0.0.0 --port $PORT`.

Environment (besides the DB_* variables db/connection.py reads; give the
server a read-only database user):
  DATAHUB_SITE_URL     Site that Analysis links point to (default
                       config.SITE_URL).
  MCP_ALLOWED_HOSTS    Comma-separated Host header values to accept, e.g.
                       "datahub-mcp.onrender.com". Turns on Host/Origin
                       checks; localhost is always checked.
  MCP_ALLOWED_ORIGINS  Comma-separated browser Origins to accept (clients
                       that send no Origin, i.e. most AI tools, are not
                       affected).
  MCP_HOST, PORT       Address `python -m mcp_server` listens on (default
                       127.0.0.1:8000).
"""

import functools
import json
import logging
import os
from pathlib import Path

import anyio.to_thread
import uvicorn
from dotenv import load_dotenv
from mcp import types
from mcp.server import Server, ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp_types.jsonrpc import INVALID_PARAMS
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

import config
from db import datahub_tools

load_dotenv()

logger = logging.getLogger(__name__)

SERVER_NAME = "pkd-rrc-datahub"
MCP_PATH = "/mcp"
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
TOOL_FAILED_MESSAGE = (
    "The DataHub couldn't run this tool right now. Please try again later."
)

INSTRUCTIONS = (
    "These tools read the PKD RRC DataHub, a public portal of polycystic "
    "kidney disease (PKD) RNA-seq datasets from GEO, reprocessed with one "
    "pipeline. They are read-only. Links from analysis_link are full URLs to "
    "the DataHub website, where researchers can plot and download the data. "
    "The resources hold the dataset table and the DataHub's methods, "
    "missing-value definitions and known limitations.\n\n" + datahub_tools.DATA_GUIDE
)

CONTENT_DIR = Path(__file__).resolve().parent.parent / "content"

# Reference text served as resources: (uri, name, title, description, file).
# The files are the same Markdown the website's Downloads and About pages show.
RESOURCE_FILES: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "datahub://datasets",
        "datasets",
        "Dataset table",
        "Every dataset in this release: BioProject, organism, publication, "
        "PKD model gene, sample type, age and sample count.",
        "downloads/datasets.md",
    ),
    (
        "datahub://about/methodology",
        "methodology",
        "Research methodology",
        "How the datasets were chosen, reprocessed and annotated.",
        "about/methodology.md",
    ),
    (
        "datahub://about/missing-values",
        "missing-values",
        "Missing values",
        'What "Not provided" and "Not applicable" mean in the metadata.',
        "about/missing-values.md",
    ),
    (
        "datahub://about/limitations",
        "limitations",
        "Known limitations",
        "Known limitations of the data and how to interpret results.",
        "about/limitations.md",
    ),
    (
        "datahub://about/how-to-cite",
        "how-to-cite",
        "How to cite",
        "How to cite the DataHub and the datasets it includes.",
        "about/how-to-cite.md",
    ),
)
_RESOURCE_PATHS = {uri: CONTENT_DIR / path for uri, *_, path in RESOURCE_FILES}

# Every tool only reads public data, so clients may run it without asking.
_READ_ONLY = types.ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

TOOLS = [
    types.Tool(
        name=spec.name,
        title=spec.title,
        description=spec.description,
        input_schema=spec.input_schema,
        annotations=_READ_ONLY,
    )
    for spec in datahub_tools.TOOL_SPECS
]


def site_url() -> str:
    """Return the website address Analysis links point to."""
    return (os.environ.get("DATAHUB_SITE_URL") or config.SITE_URL).rstrip("/")


async def list_tools(
    _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    """Return the DataHub tools."""
    return types.ListToolsResult(tools=TOOLS)


async def call_tool(
    _ctx: ServerRequestContext, params: types.CallToolRequestParams
) -> types.CallToolResult:
    """Run one tool and return its JSON result as text and structured content.

    The database queries are synchronous, so they run in a worker thread and
    don't hold up other requests. A result with an "error" key (bad
    arguments, unknown gene) is marked is_error so the model can correct
    itself; anything unexpected is logged and reported without details.
    """
    run = functools.partial(
        datahub_tools.run_tool,
        params.name,
        params.arguments or {},
        site_url=site_url(),
    )
    try:
        result = await anyio.to_thread.run_sync(run)
    except Exception:  # pylint: disable=broad-exception-caught
        # Keep the server up and the caller informed; the log has the details.
        logger.exception("Tool %r failed", params.name)
        result = {"error": TOOL_FAILED_MESSAGE}
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=json.dumps(result, default=str))],
        structured_content=json.loads(json.dumps(result, default=str)),
        is_error="error" in result,
    )


def tool_input_schema(name: str) -> dict | None:
    """Return a tool's input schema, for the SDK's request checks."""
    spec = datahub_tools.TOOLS_BY_NAME.get(name)
    return spec.input_schema if spec else None


async def list_resources(
    _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
) -> types.ListResourcesResult:
    """Return the reference text resources."""
    return types.ListResourcesResult(
        resources=[
            types.Resource(
                uri=uri,
                name=name,
                title=title,
                description=description,
                mime_type="text/markdown",
            )
            for uri, name, title, description, _path in RESOURCE_FILES
        ]
    )


async def list_resource_templates(
    _ctx: ServerRequestContext, _params: types.PaginatedRequestParams | None
) -> types.ListResourceTemplatesResult:
    """Return no resource templates: every resource has a fixed URI.

    Answered anyway because clients such as MCP Inspector ask for templates
    whenever a server offers resources, and an unregistered method is a
    "Method not found" error.
    """
    return types.ListResourceTemplatesResult(resource_templates=[])


async def read_resource(
    _ctx: ServerRequestContext, params: types.ReadResourceRequestParams
) -> types.ReadResourceResult:
    """Return one resource's Markdown text.

    An unknown URI is the caller's mistake, so it is reported as invalid
    params (the protocol's code for it) rather than as a server error.
    """
    path = _RESOURCE_PATHS.get(str(params.uri))
    if path is None:
        raise MCPError(INVALID_PARAMS, f"Unknown resource '{params.uri}'.")
    return types.ReadResourceResult(
        contents=[
            types.TextResourceContents(
                uri=str(params.uri),
                mime_type="text/markdown",
                text=path.read_text(encoding="utf-8"),
            )
        ]
    )


def build_server() -> Server:
    """Return the low-level MCP server with the DataHub's tools and resources."""
    return Server(
        SERVER_NAME,
        version=config.VERSION,
        title="PKD RRC DataHub",
        description="Read-only access to the PKD RRC DataHub's RNA-seq "
        "datasets, sample metadata and gene expression.",
        instructions=INSTRUCTIONS,
        website_url=site_url(),
        get_tool_input_schema=tool_input_schema,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_list_resource_templates=list_resource_templates,
        on_read_resource=read_resource,
    )


def _split_env(name: str) -> list[str]:
    """Return a comma-separated environment variable as a list."""
    return [
        item.strip() for item in os.environ.get(name, "").split(",") if item.strip()
    ]


def transport_security(host: str) -> TransportSecuritySettings | None:
    """Return the Host/Origin checks for the HTTP endpoint.

    The MCP specification asks HTTP servers to check these headers against
    DNS rebinding. With MCP_ALLOWED_HOSTS set, only those hosts (plus
    localhost) are accepted. Without it, a localhost server gets the SDK's
    localhost-only checks (None), and a server on a public address accepts
    any host, which is logged so a deploy without the setting is noticed.
    """
    hosts = _split_env("MCP_ALLOWED_HOSTS")
    origins = _split_env("MCP_ALLOWED_ORIGINS")
    if hosts:
        return TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[*hosts, "127.0.0.1:*", "localhost:*", "[::1]:*"],
            allowed_origins=[
                *origins,
                "http://127.0.0.1:*",
                "http://localhost:*",
                "http://[::1]:*",
            ],
        )
    if host not in LOCAL_HOSTS:
        logger.warning("MCP_ALLOWED_HOSTS is not set; accepting any Host header")
        return TransportSecuritySettings(enable_dns_rebinding_protection=False)
    return None


async def health(_request: Request) -> PlainTextResponse:
    """Answer the host's health check without touching the database."""
    return PlainTextResponse("ok")


def build_app(host: str | None = None) -> Starlette:
    """Return the ASGI app serving the MCP endpoint at /mcp and /health.

    Stateless with JSON responses: every request stands alone, so the
    server can run several workers or instances without sticky sessions,
    and there is nothing to stream since every tool answers at once.
    """
    host = host or os.environ.get("MCP_HOST") or "0.0.0.0"  # nosec B104
    return build_server().streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(host),
        host=host,
        custom_starlette_routes=[Route("/health", health)],
    )


# For `uvicorn mcp_server.server:app` (production, listening on 0.0.0.0).
app = build_app()


def main() -> None:
    """Run the server locally with uvicorn on MCP_HOST:PORT."""
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("MCP_HOST") or "127.0.0.1"
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run(build_app(host), host=host, port=port)
