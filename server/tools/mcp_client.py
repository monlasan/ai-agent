"""MCP (Model Context Protocol) client integration."""

import logging

from ..config import config

logger = logging.getLogger(__name__)


async def build_mcp_tools() -> list:
    """Connect to configured MCP servers and return their tools.

    Reads MCP_SERVER_URLS (comma-separated).  Skips any server that fails
    to connect — warns but does not raise.
    """
    if not config.mcp_server_urls.strip():
        return []

    urls = [u.strip() for u in config.mcp_server_urls.split(",") if u.strip()]
    tools: list = []

    for url in urls:
        try:
            tools.extend(await _connect_mcp_server(url))
            logger.info("MCP server connected: %s (%d tools)", url, len(tools))
        except Exception as exc:
            logger.warning("MCP server %s failed to connect: %s", url, exc)

    return tools


async def _connect_mcp_server(url: str) -> list:
    """Connect to a single MCP server and return its tool list."""
    try:
        # Try LiveKit's native MCP client first
        from livekit.agents.mcp import MCPClient  # type: ignore

        client = MCPClient(url)
        await client.connect()
        return await client.list_tools()
    except ImportError:
        pass

    try:
        # Fall back to the mcp Python package
        from mcp import ClientSession, StdioServerParameters  # type: ignore
        from mcp.client.sse import sse_client  # type: ignore

        async with sse_client(url) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                result = await session.list_tools()
                return result.tools
    except ImportError:
        raise RuntimeError(
            "Neither livekit.agents.mcp nor mcp package is installed. "
            "Install mcp>=1.5.0 to use MCP servers."
        )
