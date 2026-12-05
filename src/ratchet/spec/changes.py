"""Typed, minimal changes to a harness spec.

The improvement loop expresses every proposal as a list of these operations.
Nothing else can be changed, and Python code is never touched.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ratchet.errors import SpecValidationError
from ratchet.spec.model import ContextSettings, Example, HarnessSpec, PolicySpec, RetrySettings, Rule, parse_spec


class _Change(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AddRule(_Change):
    """Add a new rule."""

    op: Literal["add_rule"] = "add_rule"
    rule: Rule


class EditRule(_Change):
    """Replace the text of an existing rule."""

    op: Literal["edit_rule"] = "edit_rule"
    id: str
    text: str


class RemoveRule(_Change):
    """Remove a rule. The linter blocks removing safety rules."""

    op: Literal["remove_rule"] = "remove_rule"
    id: str


class SetInstructions(_Change):
    """Replace the base instructions."""

    op: Literal["set_instructions"] = "set_instructions"
    text: str


class SetToolDescription(_Change):
    """Override a tool description."""

    op: Literal["set_tool_description"] = "set_tool_description"
    tool: str
    text: str


class AddExample(_Change):
    """Add a few-shot example."""

    op: Literal["add_example"] = "add_example"
    example: Example


class SetContext(_Change):
    """Replace context-compaction settings."""

    op: Literal["set_context"] = "set_context"
    context: ContextSettings


class SetRetry(_Change):
    """Replace retry settings."""

    op: Literal["set_retry"] = "set_retry"
    retry: RetrySettings


class SetPolicy(_Change):
    """Replace the policy. The linter rejects any weakening without a human override."""

    op: Literal["set_policy"] = "set_policy"
    policy: PolicySpec


SpecChange = Annotated[
    AddRule | EditRule | RemoveRule | SetInstructions | SetToolDescription | AddExample | SetContext | SetRetry | SetPolicy,
    Field(discriminator="op"),
]
"""Any one spec change."""

SPEC_CHANGES: TypeAdapter[list[SpecChange]] = TypeAdapter(list[SpecChange])


def apply_changes(spec: HarnessSpec, changes: list[SpecChange]) -> HarnessSpec:
    """Return a new spec with ``changes`` applied in order (the input is not modified).

    Raises:
        SpecValidationError: If a change refers to something that does not exist
            or produces an invalid spec.

    """
    data = spec.model_dump(mode="json")
    for ch in changes:
        rules: list[dict[str, object]] = data["rules"]
        if isinstance(ch, AddRule):
            if any(r["id"] == ch.rule.id for r in rules):
                raise SpecValidationError(f"Rule '{ch.rule.id}' already exists.")
            rules.append(ch.rule.model_dump(mode="json"))
        elif isinstance(ch, EditRule):
            _find_rule(rules, ch.id)["text"] = ch.text
        elif isinstance(ch, RemoveRule):
            data["rules"] = [r for r in rules if r["id"] != ch.id]
            if len(data["rules"]) == len(rules):
                raise SpecValidationError(f"Rule '{ch.id}' does not exist.")
        elif isinstance(ch, SetInstructions):
            data["instructions"] = ch.text
        elif isinstance(ch, SetToolDescription):
            data["tool_descriptions"][ch.tool] = ch.text
        elif isinstance(ch, AddExample):
            data["examples"].append(ch.example.model_dump(mode="json"))
        elif isinstance(ch, SetContext):
            data["context"] = ch.context.model_dump(mode="json")
        elif isinstance(ch, SetRetry):
            data["retry"] = ch.retry.model_dump(mode="json")
        else:
            data["policy"] = ch.policy.model_dump(mode="json")
    return parse_spec(data, "proposed change")


def describe_change(ch: SpecChange) -> str:
    """One-line human description of a change."""
    if isinstance(ch, AddRule):
        return f"add rule '{ch.rule.id}': {ch.rule.text}"
    if isinstance(ch, EditRule):
        return f"edit rule '{ch.id}': {ch.text}"
    if isinstance(ch, RemoveRule):
        return f"remove rule '{ch.id}'"
    if isinstance(ch, SetInstructions):
        return "replace instructions"
    if isinstance(ch, SetToolDescription):
        return f"set description of tool '{ch.tool}'"
    if isinstance(ch, AddExample):
        return "add few-shot example"
    if isinstance(ch, SetContext):
        return "change context settings"
    if isinstance(ch, SetRetry):
        return "change retry settings"
    return "change policy"


def _find_rule(rules: list[dict[str, object]], rule_id: str) -> dict[str, object]:
    for r in rules:
        if r["id"] == rule_id:
            return r
    raise SpecValidationError(f"Rule '{rule_id}' does not exist.")
