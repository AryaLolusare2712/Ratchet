"""A registry of tools plus a decorator for defining tools from functions."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterable, Iterator
from typing import Any

from pydantic import BaseModel

from ratchet.errors import ConfigError, NotFoundError
from ratchet.tools.base import EffectClass, StatusCheck, Tool, ToolContext


class ToolRegistry:
    """An ordered collection of tools, looked up by name."""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        self._tools: dict[str, Tool] = {}
        for t in tools:
            self.add(t)

    def add(self, tool: Tool) -> None:
        """Register a tool.

        Raises:
            ConfigError: If a tool with the same name is already registered.

        """
        if tool.name in self._tools:
            raise ConfigError(f"Duplicate tool name '{tool.name}'.", hint="Tool names must be unique.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool:
        """Return the tool called ``name``.

        Raises:
            NotFoundError: If no such tool exists.

        """
        try:
            return self._tools[name]
        except KeyError:
            raise NotFoundError(f"Unknown tool '{name}'.", hint=f"Known tools: {', '.join(self._tools)}") from None

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __iter__(self) -> Iterator[Tool]:
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)

    def names(self) -> list[str]:
        """Return tool names in registration order."""
        return list(self._tools)


def tool(
    *,
    effect: EffectClass,
    name: str | None = None,
    description: str | None = None,
    args_model: type[BaseModel] | None = None,
    status_check: StatusCheck | None = None,
    idempotent_args: tuple[str, ...] | None = None,
) -> Callable[[Callable[..., Any]], Tool]:
    """Turn a function into a :class:`Tool`.

    The function receives validated arguments as keyword arguments. If it has a
    parameter named ``ctx`` it also receives the :class:`ToolContext`.

    Example:
        ```python
        class RefundArgs(BaseModel):
            order_id: str
            amount: float

        @tool(effect=EffectClass.IRREVERSIBLE, args_model=RefundArgs)
        def issue_refund(order_id: str, amount: float, ctx: ToolContext) -> dict:
            return payments.refund(order_id, amount, idempotency_key=ctx.idempotency_key)
        ```

    """

    def wrap(fn: Callable[..., Any]) -> Tool:
        wants_ctx = "ctx" in inspect.signature(fn).parameters
        doc = inspect.getdoc(fn) or ""

        def handler(args: dict[str, Any], ctx: ToolContext) -> Any:
            if wants_ctx:
                return fn(**args, ctx=ctx)
            return fn(**args)

        return Tool(
            name=name or fn.__name__,
            description=description or doc.split("\n\n")[0],
            handler=handler,
            effect=effect,
            args_model=args_model,
            status_check=status_check,
            idempotent_args=idempotent_args,
        )

    return wrap
