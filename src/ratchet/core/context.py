"""Deterministic context compaction.

When the conversation grows past the spec's limits, older turns are replaced by
one summary message. The summary is built mechanically (tool names, arguments
and truncated results), not by a model, so it is deterministic: a resumed run
compacts in exactly the same way as the original run did.
"""

from __future__ import annotations

from ratchet._util import canonical_json
from ratchet.models.base import Message
from ratchet.models.scripted import estimate_tokens
from ratchet.spec.model import ContextSettings

_MAX_RESULT_CHARS = 160


def estimate_messages_tokens(messages: list[Message]) -> int:
    """Deterministic token estimate for a list of messages."""
    return estimate_tokens(canonical_json([m.model_dump() for m in messages]))


def compact(messages: list[Message], settings: ContextSettings) -> list[Message]:
    """Return ``messages``, compacted if they exceed the configured limits.

    The first message (the task) is always kept. The last
    ``keep_last_messages`` messages are kept verbatim, starting at an assistant
    turn so that tool calls are never separated from their results. Everything
    in between becomes one ``summary`` message.
    """
    too_many = len(messages) > settings.max_messages
    too_big = estimate_messages_tokens(messages) > settings.compact_threshold_tokens
    if not (too_many or too_big) or len(messages) <= settings.keep_last_messages + 2:
        return messages
    cut = len(messages) - settings.keep_last_messages
    while cut < len(messages) and messages[cut].role != "assistant":
        cut += 1
    if cut <= 1 or cut >= len(messages):
        return messages
    head, middle, tail = messages[0], messages[1:cut], messages[cut:]
    return [head, Message(role="summary", text=summarise(middle)), *tail]


def summarise(messages: list[Message]) -> str:
    """Mechanical summary of a span of messages."""
    lines: list[str] = []
    for m in messages:
        if m.role == "summary":
            lines.append(m.text)
            continue
        if m.text:
            who = "assistant" if m.role == "assistant" else "user"
            lines.append(f"{who}: {_clip(m.text)}")
        for c in m.tool_calls:
            lines.append(f"called {c.name}({_clip(canonical_json(c.arguments))})")
        for r in m.tool_results:
            status = "error" if r.is_error else "result"
            lines.append(f"{r.name} {status}: {_clip(r.content)}")
    return "\n".join(lines)


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= _MAX_RESULT_CHARS else text[: _MAX_RESULT_CHARS - 3] + "..."
