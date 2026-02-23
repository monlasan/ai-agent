"""Tool registry — assembles all available tools for the agent."""

import logging

from .system import calculate, get_current_datetime, web_search
from .browser import browse_url, extract_page_data
from .mcp_client import build_mcp_tools

logger = logging.getLogger(__name__)

BUILTIN_TOOLS = [get_current_datetime, web_search, calculate, browse_url, extract_page_data]


async def get_all_tools(include_mcp: bool = True) -> list:
    """Return all tools: built-ins + MCP tools (if enabled and available)."""
    tools = list(BUILTIN_TOOLS)
    if include_mcp:
        mcp_tools = await build_mcp_tools()
        if mcp_tools:
            logger.info("Loaded %d MCP tools", len(mcp_tools))
            tools.extend(mcp_tools)
    return tools
