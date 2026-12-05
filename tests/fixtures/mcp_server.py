"""A tiny MCP server used by the tests (stdio transport)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

server = MCPServer("ratchet-test")
SENT: list[str] = []


@server.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_weather(city: str) -> dict[str, object]:
    """Current weather for a city."""
    return {"city": city, "temp_c": 21}


@server.tool(annotations=ToolAnnotations(destructive_hint=True))
def send_message(to: str, text: str) -> str:
    """Send a message."""
    SENT.append(f"{to}:{text}")
    return f"sent to {to}"


@server.tool()
def fail() -> str:
    """Always fails."""
    raise ValueError("boom")


if __name__ == "__main__":
    server.run(transport="stdio")
