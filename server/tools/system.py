"""Built-in system tools: datetime, web search, calculator."""

import ast
import logging
import operator
from datetime import datetime, timezone

import httpx
from livekit.agents import function_tool

logger = logging.getLogger(__name__)

# ── Safe AST evaluator ───────────────────────────────────────────────────────

_SAFE_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"Unsupported constant: {node.value!r}")
    if isinstance(node, ast.BinOp):
        op = _SAFE_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        return op(_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.UnaryOp):
        op = _SAFE_OPS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op(_eval_node(node.operand))
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


# ── Tools ────────────────────────────────────────────────────────────────────

@function_tool
async def get_current_datetime() -> str:
    """Return the current date and time in ISO 8601 format (UTC)."""
    return datetime.now(timezone.utc).isoformat()


@function_tool
async def web_search(query: str) -> str:
    """Search the web using DuckDuckGo and return the top results.

    Args:
        query: The search query.
    """
    url = "https://api.duckduckgo.com/"
    params = {"q": query, "format": "json", "no_redirect": "1", "no_html": "1"}
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()

        results: list[str] = []

        # Abstract (main answer box)
        if data.get("AbstractText"):
            results.append(f"Summary: {data['AbstractText']}")

        # Related topics
        for topic in data.get("RelatedTopics", [])[:5]:
            if isinstance(topic, dict) and topic.get("Text"):
                results.append(f"- {topic['Text']}")

        if results:
            return "\n".join(results)
        return "No results found."
    except Exception as exc:
        logger.warning("web_search error: %s", exc)
        return f"Search failed: {exc}"


@function_tool
async def calculate(expression: str) -> str:
    """Evaluate a mathematical expression safely (no code execution).

    Supports: +, -, *, /, //, %, ** and parentheses.

    Args:
        expression: A mathematical expression, e.g. "(3 + 4) * 2".
    """
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        result = _eval_node(tree.body)
        return str(result)
    except Exception as exc:
        return f"Error: {exc}"
