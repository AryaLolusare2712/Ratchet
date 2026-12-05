"""The provider-neutral model interface.

Every provider (Anthropic, OpenAI, Gemini, OpenAI-compatible, scripted) turns a
:class:`ModelRequest` into a :class:`ModelResponse`. The agent loop only ever
sees these types, so providers are interchangeable.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    """A tool call requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict[str, Any])


class ToolResult(BaseModel):
    """The result of a tool call, sent back to the model."""

    call_id: str
    name: str
    content: str
    is_error: bool = False


class Message(BaseModel):
    """One message in the conversation.

    ``role`` is ``user`` (a person, or tool results), ``assistant`` (the model)
    or ``summary`` (a compacted summary of earlier turns, sent as user text).
    """

    role: Literal["user", "assistant", "summary"]
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list[ToolCall])
    tool_results: list[ToolResult] = Field(default_factory=list[ToolResult])


class ToolSpec(BaseModel):
    """A tool as presented to the model."""

    name: str
    description: str
    parameters: dict[str, Any]


class ModelRequest(BaseModel):
    """Everything a provider needs for one model call."""

    model: str
    system: str
    messages: list[Message]
    tools: list[ToolSpec] = Field(default_factory=list[ToolSpec])
    max_output_tokens: int = 1024
    metadata: dict[str, Any] = Field(default_factory=dict[str, Any])
    """Extra, provider-ignored data (the scripted model uses it for seeds)."""


class Usage(BaseModel):
    """Token usage for one call."""

    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        """Input plus output tokens."""
        return self.input_tokens + self.output_tokens


class ModelResponse(BaseModel):
    """A provider's answer, normalised."""

    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list[ToolCall])
    usage: Usage = Field(default_factory=Usage)
    cost_usd: float = 0.0
    model: str = ""
    provider: str = ""
    stop_reason: str = ""
    latency_s: float = 0.0


@runtime_checkable
class ModelProvider(Protocol):
    """Interface every model provider implements."""

    name: str
    """Provider name, e.g. ``anthropic``. Used in traces as ``gen_ai.provider.name``."""

    model: str
    """Default model ID used when a request does not override it."""

    def complete(self, request: ModelRequest) -> ModelResponse:
        """Run one model call and return a normalised response."""
        ...
