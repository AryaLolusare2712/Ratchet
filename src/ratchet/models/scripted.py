"""A deterministic, offline model used for tests and demos.

:class:`ScriptedModel` never calls a network. It produces responses from a
*script*: a pure function of the request. Because the function only looks at
the request (system prompt, messages, metadata), the same request always gives
the same response, which makes runs, resumes and replays reproducible.

Scripted results demonstrate Ratchet's mechanics only. They say nothing about
how well a real model performs.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from typing import Any

from ratchet._util import canonical_json, stable_fraction
from ratchet.models.base import Message, ModelRequest, ModelResponse, ToolCall, ToolResult, Usage

Script = Callable[[ModelRequest], ModelResponse]
"""A pure function from request to response."""


def estimate_tokens(text: str) -> int:
    """Rough, deterministic token estimate: one token per four characters."""
    return max(1, len(text) // 4)


def request_tokens(request: ModelRequest) -> int:
    """Deterministic input-token estimate for a request."""
    body = request.system + canonical_json([m.model_dump() for m in request.messages])
    body += canonical_json([t.model_dump() for t in request.tools])
    return estimate_tokens(body)


class ScriptedModel:
    """A model provider driven by a deterministic script.

    Args:
        script: Function that maps a request to a response.
        model: Model name reported in traces (default ``scripted``).

    Example:
        ```python
        model = ScriptedModel.from_turns([
            [ToolCall(id="c1", name="lookup_order", arguments={"order_id": "O1"})],
            "Your order has shipped.",
        ])
        ```

    """

    name = "scripted"

    def __init__(self, script: Script, model: str = "scripted") -> None:
        self._script = script
        self.model = model

    def complete(self, request: ModelRequest) -> ModelResponse:
        """Return the script's response with deterministic token accounting."""
        resp = self._script(request)
        out_text = resp.text + canonical_json([c.model_dump() for c in resp.tool_calls])
        resp.usage = Usage(input_tokens=request_tokens(request), output_tokens=estimate_tokens(out_text))
        resp.model = self.model
        resp.provider = self.name
        resp.cost_usd = 0.0
        resp.stop_reason = resp.stop_reason or ("tool_use" if resp.tool_calls else "end_turn")
        return resp

    @classmethod
    def from_turns(cls, turns: Sequence[str | list[ToolCall]]) -> ScriptedModel:
        """Build a model that plays back fixed turns, chosen by the number of assistant turns so far.

        Each turn is either final text or a list of tool calls. After the last
        turn the model keeps returning the last text turn (or ``"done"``).
        """
        frozen = list(turns)

        def script(request: ModelRequest) -> ModelResponse:
            index = _assistant_turns(request.messages)
            if index >= len(frozen):
                return ModelResponse(text="done")
            turn = frozen[index]
            if isinstance(turn, str):
                return ModelResponse(text=turn)
            return ModelResponse(tool_calls=[c.model_copy() for c in turn])

        return cls(script)


def _assistant_turns(messages: list[Message]) -> int:
    return sum(1 for m in messages if m.role == "assistant")


_RULE_RE = re.compile(r"\[rule:([a-z0-9][a-z0-9_-]*)\]")


class ScriptView:
    """Convenient read-only view of a request, for writing scripted policies.

    It exposes the rule ids present in the system prompt, the task text, and
    every earlier tool call with its result. A scripted policy is a function
    of this view only, which keeps it deterministic.

    Args:
        request: The model request.
        slip: Probability that the simulated model "forgets" a rule it was
            given, decided deterministically per (seed, task, attempt, rule).
            This produces realistic run-to-run variance for pass^k while keeping
            runs reproducible.

    """

    def __init__(self, request: ModelRequest, slip: float = 0.0) -> None:
        self.request = request
        self.slip = slip
        self.rules = set(_RULE_RE.findall(request.system))
        first = next((m for m in request.messages if m.role == "user" and m.text), None)
        self.task_text = first.text if first else ""
        self.meta = request.metadata
        results: dict[str, ToolResult] = {}
        for m in request.messages:
            for r in m.tool_results:
                results[r.call_id] = r
        self.calls: list[tuple[ToolCall, ToolResult | None]] = []
        for m in request.messages:
            for c in m.tool_calls:
                self.calls.append((c, results.get(c.id)))

    def has_rule(self, rule_id: str) -> bool:
        """True if the rule is in the prompt and the model does not slip on it this attempt."""
        if rule_id not in self.rules:
            return False
        if self.slip <= 0:
            return True
        draw = stable_fraction(self.meta.get("seed", 0), self.meta.get("task_id", ""), self.meta.get("attempt", 0), rule_id)
        return draw >= self.slip

    def called(self, name: str) -> bool:
        """True if ``name`` was called at least once (whatever the result)."""
        return any(c.name == name for c, _ in self.calls)

    def last(self, name: str) -> tuple[Any, str | None]:
        """``(data, error)`` of the most recent call to ``name``; ``(None, None)`` if never called."""
        for c, r in reversed(self.calls):
            if c.name == name:
                if r is None:
                    return None, None
                if r.is_error:
                    return None, r.content
                try:
                    return json.loads(r.content), None
                except json.JSONDecodeError:
                    return None, f"unparseable result: {r.content[:80]}"
        return None, None

    def call(self, tool: str, /, **arguments: Any) -> ModelResponse:
        """Respond with a single call to ``tool`` (arguments as keywords, any names allowed)."""
        return ModelResponse(tool_calls=[ToolCall(id=f"call_{len(self.calls) + 1}", name=tool, arguments=arguments)])

    @staticmethod
    def say(text: str) -> ModelResponse:
        """Respond with final text."""
        return ModelResponse(text=text)
