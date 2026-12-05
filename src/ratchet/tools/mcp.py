"""Load tools from a Model Context Protocol (MCP) server.

Requires the ``mcp`` extra (``pip install "ratchet-agents[mcp]"``). Uses the
official SDK's :class:`mcp.Client`, which speaks stdio (a local server process),
Streamable HTTP (a URL) or an in-process server object.

Ratchet's runtime is synchronous, so :class:`MCPToolset` runs the async client
on a private event loop in a background thread and exposes plain functions.

**Effect classes.** MCP tool annotations (``readOnlyHint``, ``idempotentHint``,
``destructiveHint``) are *hints supplied by the server*; the MCP specification
says clients should not rely on them unless the server is trusted. By default
every MCP tool is therefore treated as :attr:`EffectClass.IRREVERSIBLE` (the
safest choice: never blindly retried, escalated if a crash leaves its outcome
unknown). Map tools explicitly with ``effects={...}`` or pass
``trust_annotations=True`` for servers you control.

The idempotency key of each call is sent in the request's ``_meta`` as
``ratchet/idempotency_key`` so servers that support deduplication can use it.

Example:
    ```python
    from mcp import StdioServerParameters
    from ratchet.tools.mcp import MCPToolset

    with MCPToolset(StdioServerParameters(command="python", args=["server.py"]),
                    effects={"get_weather": "read"}) as toolset:
        agent = Agent(spec=spec, model=model, tools=toolset.tools(), journal=journal)
        agent.run("What's the weather in Lisbon?")
    ```

"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import threading
from collections.abc import Coroutine, Mapping
from typing import Any, TypeVar, cast

from ratchet.errors import ProviderNotInstalledError, ToolExecutionError, ToolTimeoutError
from ratchet.tools.base import EffectClass, Tool, ToolContext

T = TypeVar("T")

IDEMPOTENCY_META_KEY = "ratchet/idempotency_key"


def effect_from_annotations(annotations: Any, trust: bool) -> EffectClass:
    """Map MCP tool annotations to an effect class.

    Untrusted servers always get ``IRREVERSIBLE``. For trusted servers:
    read-only tools are ``READ``; idempotent, non-destructive tools are
    ``IDEMPOTENT_WRITE``; everything else is ``IRREVERSIBLE``.
    """
    if not trust or annotations is None:
        return EffectClass.IRREVERSIBLE
    if getattr(annotations, "read_only_hint", None) is True:
        return EffectClass.READ
    if getattr(annotations, "idempotent_hint", None) is True and getattr(annotations, "destructive_hint", None) is not True:
        return EffectClass.IDEMPOTENT_WRITE
    return EffectClass.IRREVERSIBLE


class MCPToolset:
    """A connection to one MCP server whose tools can be used by an :class:`~ratchet.Agent`.

    Args:
        server: What :class:`mcp.Client` accepts: ``StdioServerParameters`` (spawn
            a local server), a URL string (Streamable HTTP), or a server object.
        effects: Effect class per tool name (``"read"``, ``"idempotent_write"``,
            ``"irreversible"`` or :class:`EffectClass`). Overrides annotations.
        trust_annotations: Derive effect classes from the server's annotations.
        include: If given, only load these tool names.
        prefix: Prefix added to every tool name (to avoid clashes between servers).
        timeout_s: Timeout for connecting and for each call.

    """

    def __init__(
        self,
        server: Any,
        *,
        effects: Mapping[str, EffectClass | str] | None = None,
        trust_annotations: bool = False,
        include: list[str] | None = None,
        prefix: str = "",
        timeout_s: float = 60.0,
    ) -> None:
        try:
            from mcp import Client
        except ImportError as exc:  # pragma: no cover - depends on installed extras
            raise ProviderNotInstalledError(
                "MCP support is not installed.", hint='Install it with: pip install "ratchet-agents[mcp]"'
            ) from exc
        self._client_cls = Client
        self.server = server
        self.effects = {k: EffectClass(v) for k, v in (effects or {}).items()}
        self.trust_annotations = trust_annotations
        self.include = set(include) if include is not None else None
        self.prefix = prefix
        self.timeout_s = timeout_s
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="ratchet-mcp", daemon=True)
        self._client: Any = None
        self._tools: list[Tool] | None = None
        self._ready = threading.Event()
        self._stop: asyncio.Event | None = None
        self._serve: concurrent.futures.Future[None] | None = None

    # ------------------------------------------------------------------ lifecycle
    def connect(self) -> MCPToolset:
        """Start the server connection (called automatically by ``with``)."""
        if self._serve is not None:
            return self
        self._thread.start()
        self._serve = asyncio.run_coroutine_threadsafe(self._own_client(), self._loop)
        if not self._ready.wait(self.timeout_s) or self._serve.done():
            if self._serve.done() and self._serve.exception() is not None:
                exc = self._serve.exception()
                self._shutdown_loop()
                raise ToolExecutionError(f"Could not connect to the MCP server: {exc}") from exc
            self._shutdown_loop()
            raise ToolTimeoutError(f"Connecting to the MCP server took longer than {self.timeout_s:g}s.")
        return self

    async def _own_client(self) -> None:
        # One task enters and exits the client context (anyio cancel scopes
        # require that); calls run as separate tasks on the same loop.
        self._stop = asyncio.Event()
        async with self._client_cls(self.server, read_timeout_seconds=self.timeout_s) as client:
            self._client = client
            self._ready.set()
            await self._stop.wait()

    def close(self) -> None:
        """Close the connection and stop the background loop."""
        if self._serve is not None and self._stop is not None and not self._serve.done():
            self._loop.call_soon_threadsafe(self._stop.set)
            with contextlib.suppress(Exception):
                self._serve.result(timeout=self.timeout_s)
        self._client = None
        self._shutdown_loop()

    def _shutdown_loop(self) -> None:
        if self._thread.is_alive():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=5)

    def __enter__(self) -> MCPToolset:
        return self.connect()

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------ tools
    def tools(self) -> list[Tool]:
        """The server's tools as Ratchet :class:`~ratchet.tools.Tool` objects."""
        if self._tools is None:
            self.connect()
            listed: list[Any] = []
            cursor: str | None = None
            while True:
                page = self._run(self._client.list_tools(cursor=cursor))
                listed.extend(page.tools)
                cursor = getattr(page, "next_cursor", None)
                if not cursor:
                    break
            self._tools = [self._wrap(t) for t in listed if self.include is None or t.name in self.include]
        return list(self._tools)

    def _wrap(self, spec: Any) -> Tool:
        remote = spec.name
        name = f"{self.prefix}{remote}"
        effect = self.effects.get(remote) or self.effects.get(name) or effect_from_annotations(spec.annotations, self.trust_annotations)

        def handler(args: dict[str, Any], ctx: ToolContext) -> Any:
            return self.call(remote, args, idempotency_key=ctx.idempotency_key)

        schema = dict(spec.input_schema or {"type": "object", "properties": {}})
        return Tool(name=name, description=spec.description or spec.title or remote, handler=handler, effect=effect, parameters=schema)

    def call(self, name: str, arguments: dict[str, Any], idempotency_key: str | None = None) -> Any:
        """Call a tool and convert the MCP result to plain data.

        Returns ``structured_content`` when the server provides it, otherwise
        the concatenated text content.

        Raises:
            ToolExecutionError: If the server reports a tool error.
            ToolTimeoutError: If the call does not finish in ``timeout_s``.

        """
        meta = cast("Any", {IDEMPOTENCY_META_KEY: idempotency_key}) if idempotency_key else None
        result = self._run(self._client.call_tool(name, arguments, meta=meta))
        text = "\n".join(str(getattr(c, "text", "")) for c in result.content if getattr(c, "type", "") == "text")
        if result.is_error:
            raise ToolExecutionError(f"MCP tool '{name}' failed: {text or 'no details'}")
        if result.structured_content is not None:
            return result.structured_content
        others = [getattr(c, "type", "unknown") for c in result.content if getattr(c, "type", "") != "text"]
        if others and not text:
            return {"content_types": others}
        return text

    def _run(self, coro: Coroutine[Any, Any, T]) -> T:
        fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return fut.result(timeout=self.timeout_s)
        except TimeoutError as exc:
            fut.cancel()
            raise ToolTimeoutError(f"MCP request timed out after {self.timeout_s:g}s.") from exc


def load_mcp_tools(server: Any, **kwargs: Any) -> tuple[MCPToolset, list[Tool]]:
    """Connect to ``server`` and return the open toolset plus its tools. Close the toolset when done."""
    toolset = MCPToolset(server, **kwargs).connect()
    return toolset, toolset.tools()
