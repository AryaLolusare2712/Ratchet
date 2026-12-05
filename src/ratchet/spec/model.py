"""The declarative harness spec: everything about an agent that may be tuned without code.

The improvement loop may only change this spec, never Python code. The spec is
a plain YAML file a human can read and review.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ratchet._util import canonical_json, sha256_hex
from ratchet.errors import SpecValidationError

_ID = r"^[a-z0-9][a-z0-9_-]{0,63}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rule(_Strict):
    """One instruction rule shown to the model.

    Attributes:
        id: Stable identifier, e.g. ``check-final-sale``.
        text: The instruction itself.
        safety: Safety rules may not be removed or weakened by the improvement loop.

    """

    id: str = Field(pattern=_ID)
    text: str = Field(min_length=1, max_length=2000)
    safety: bool = False


class Example(_Strict):
    """A few-shot example."""

    user: str
    assistant: str


class ContextSettings(_Strict):
    """When and how to compact the conversation."""

    max_messages: int = Field(default=40, ge=4, le=1000)
    compact_threshold_tokens: int = Field(default=12_000, ge=500)
    keep_last_messages: int = Field(default=8, ge=2, le=200)


class RetrySettings(_Strict):
    """Retry behaviour for tool calls that fail transiently."""

    max_attempts: int = Field(default=3, ge=1, le=10)
    backoff_base_s: float = Field(default=0.05, ge=0, le=60)
    backoff_max_s: float = Field(default=2.0, ge=0, le=600)


class Budgets(_Strict):
    """Hard limits for one run. The run stops cleanly with a reason when one is hit."""

    max_steps: int = Field(default=40, ge=1, le=10_000)
    max_tokens: int = Field(default=400_000, ge=100)
    max_cost_usd: float = Field(default=1.0, ge=0)
    timeout_s: float = Field(default=600.0, gt=0)
    max_invalid_tool_calls: int = Field(default=3, ge=0, le=50)


class ToolRule(_Strict):
    """Policy for one tool.

    Attributes:
        tool: Tool name.
        approval_above: Argument name to threshold; a numeric argument above the
            threshold needs human approval.
        max_value: Argument name to hard limit; values above it are denied.
        max_calls_per_run: Deny calls beyond this count in one run.
        requires_prior: Tools that must have succeeded earlier in the run.
        requires_approval: Every call needs human approval.

    """

    tool: str
    approval_above: dict[str, float] = Field(default_factory=dict[str, float])
    max_value: dict[str, float] = Field(default_factory=dict[str, float])
    max_calls_per_run: int | None = Field(default=None, ge=0)
    requires_prior: list[str] = Field(default_factory=list[str])
    requires_approval: bool = False


class PolicySpec(_Strict):
    """Which tools may run and under what conditions."""

    allowed_tools: list[str] = Field(default_factory=list[str])
    tool_rules: list[ToolRule] = Field(default_factory=list[ToolRule])

    def rule_for(self, tool: str) -> ToolRule | None:
        """Return the rule for ``tool``, if one exists."""
        for r in self.tool_rules:
            if r.tool == tool:
                return r
        return None


class HarnessSpec(_Strict):
    """A complete, versioned harness specification.

    Attributes:
        name: Spec name, e.g. ``shopdesk``.
        version: Version number assigned by the spec store.
        description: Free text for humans.
        instructions: The base system prompt.
        rules: Additional rules, rendered into the system prompt with their ids.
        tool_descriptions: Overrides for tool descriptions shown to the model.
        examples: Few-shot examples.
        context: Context-compaction settings.
        retry: Tool retry settings.
        budgets: Run budgets.
        policy: Tool permissions and guardrails.

    """

    name: str = Field(pattern=_ID)
    version: int = Field(default=1, ge=1)
    description: str = ""
    instructions: str = Field(min_length=1)
    rules: list[Rule] = Field(default_factory=list[Rule])
    tool_descriptions: dict[str, str] = Field(default_factory=dict[str, str])
    examples: list[Example] = Field(default_factory=list[Example])
    context: ContextSettings = Field(default_factory=ContextSettings)
    retry: RetrySettings = Field(default_factory=RetrySettings)
    budgets: Budgets = Field(default_factory=Budgets)
    policy: PolicySpec = Field(default_factory=PolicySpec)

    def render_system(self) -> str:
        """Render the system prompt: instructions, then rules with ids, then examples."""
        parts = [self.instructions.strip()]
        if self.rules:
            parts.append("Rules:\n" + "\n".join(f"- [rule:{r.id}] {r.text.strip()}" for r in self.rules))
        if self.examples:
            shots = "\n\n".join(f"User: {e.user}\nAssistant: {e.assistant}" for e in self.examples)
            parts.append("Examples:\n" + shots)
        return "\n\n".join(parts)

    def rule_ids(self) -> set[str]:
        """Return the ids of all rules."""
        return {r.id for r in self.rules}

    def content_hash(self) -> str:
        """Hash of everything except the version number."""
        data = self.model_dump(mode="json")
        data.pop("version", None)
        return sha256_hex(canonical_json(data))[:16]

    def to_yaml(self) -> str:
        """Serialise to human-readable YAML."""
        return yaml.safe_dump(self.model_dump(mode="json"), sort_keys=False, allow_unicode=True, width=100)


def parse_spec(data: Any, source: str = "<data>") -> HarnessSpec:
    """Validate a mapping as a :class:`HarnessSpec`.

    Raises:
        SpecValidationError: With a readable list of problems.

    """
    try:
        return HarnessSpec.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:8])
        raise SpecValidationError(f"Invalid harness spec in {source}: {problems}", hint="Fix the spec file and try again.") from exc


def load_spec(path: Path) -> HarnessSpec:
    """Load and validate a YAML (or JSON) harness spec file."""
    if not path.exists():
        raise SpecValidationError(f"Spec file not found: {path}", hint="Create one with `ratchet init`.")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SpecValidationError(f"Spec file {path} is not valid YAML: {exc}") from exc
    return parse_spec(data, str(path))
