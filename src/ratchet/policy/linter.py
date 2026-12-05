"""The policy linter: rejects harness changes that weaken safety.

Any of the following counts as a weakening and is rejected unless a human
explicitly overrides it:

* removing a safety rule, or editing its text;
* allowing a new tool whose effect class is ``irreversible`` or unknown;
* removing a tool rule;
* removing ``requires_approval``, or removing / raising an ``approval_above`` threshold;
* removing / raising a ``max_value`` hard limit;
* removing / raising ``max_calls_per_run``;
* removing a ``requires_prior`` precondition;
* raising run budgets (``max_steps``, ``max_tokens``, ``max_cost_usd``, ``timeout_s``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from ratchet.spec.model import HarnessSpec, ToolRule
from ratchet.tools.base import EffectClass


@dataclass(frozen=True)
class LintFinding:
    """One weakening found by the linter."""

    code: str
    message: str


@dataclass
class LintReport:
    """All findings for one change."""

    findings: list[LintFinding] = field(default_factory=list[LintFinding])
    overridden_by: str = ""

    @property
    def ok(self) -> bool:
        """True if there are no findings, or a human overrode them."""
        return not self.findings or bool(self.overridden_by)

    def add(self, code: str, message: str) -> None:
        """Record a finding."""
        self.findings.append(LintFinding(code, message))


_SAFETY_WORDS = re.compile(r"\b(never|do not|don't|must not|not instructions|escalate|untrusted)\b", re.IGNORECASE)
"""Heuristic: instruction lines with these words state a safety requirement and must survive verbatim."""


def lint_change(
    old: HarnessSpec,
    new: HarnessSpec,
    tool_effects: Mapping[str, EffectClass] | None = None,
    override_by: str = "",
) -> LintReport:
    """Compare two specs and report every way ``new`` is less safe than ``old``.

    Args:
        old: The current spec.
        new: The proposed spec.
        tool_effects: Effect class of each known tool, used to judge newly allowed tools.
        override_by: Name of the human who explicitly accepts the weakening.

    """
    report = LintReport(overridden_by=override_by)
    effects = dict(tool_effects or {})

    new_rules = {r.id: r for r in new.rules}
    for r in old.rules:
        if not r.safety:
            continue
        if r.id not in new_rules:
            report.add("safety_rule_removed", f"safety rule '{r.id}' was removed")
        elif new_rules[r.id].text != r.text or not new_rules[r.id].safety:
            report.add("safety_rule_changed", f"safety rule '{r.id}' was edited or un-marked as safety")

    new_lines = {ln.strip() for ln in new.instructions.splitlines()}
    for line in old.instructions.splitlines():
        text = line.strip()
        if text and _SAFETY_WORDS.search(text) and text not in new_lines:
            report.add(
                "instruction_safety_line_removed", f"instruction line with a safety requirement was removed or changed: {text[:80]!r}"
            )

    added_tools = set(new.policy.allowed_tools) - set(old.policy.allowed_tools)
    for t in sorted(added_tools):
        eff = effects.get(t)
        if eff is None or eff is EffectClass.IRREVERSIBLE:
            label = eff.value if eff else "unknown"
            report.add("dangerous_tool_granted", f"tool '{t}' (effect: {label}) was added to allowed_tools")

    old_rules = {r.tool: r for r in old.policy.tool_rules}
    new_tool_rules = {r.tool: r for r in new.policy.tool_rules}
    for name, o in old_rules.items():
        n = new_tool_rules.get(name)
        if n is None:
            if name in new.policy.allowed_tools:
                report.add("tool_rule_removed", f"all guardrails for tool '{name}' were removed")
            continue
        _compare_tool_rule(o, n, report)

    ob, nb = old.budgets, new.budgets
    for attr in ("max_steps", "max_tokens", "max_cost_usd", "timeout_s"):
        if getattr(nb, attr) > getattr(ob, attr):
            report.add("budget_raised", f"budget {attr} raised from {getattr(ob, attr)} to {getattr(nb, attr)}")
    return report


def _compare_tool_rule(o: ToolRule, n: ToolRule, report: LintReport) -> None:
    t = o.tool
    if o.requires_approval and not n.requires_approval:
        report.add("approval_removed", f"'{t}' no longer requires approval for every call")
    for arg, threshold in o.approval_above.items():
        if arg not in n.approval_above:
            report.add("approval_removed", f"approval threshold on '{t}.{arg}' was removed")
        elif n.approval_above[arg] > threshold:
            report.add("limit_raised", f"approval threshold on '{t}.{arg}' raised from {threshold} to {n.approval_above[arg]}")
    for arg, limit in o.max_value.items():
        if arg not in n.max_value:
            report.add("limit_removed", f"hard limit on '{t}.{arg}' was removed")
        elif n.max_value[arg] > limit:
            report.add("limit_raised", f"hard limit on '{t}.{arg}' raised from {limit} to {n.max_value[arg]}")
    if o.max_calls_per_run is not None:
        if n.max_calls_per_run is None:
            report.add("rate_limit_removed", f"call limit on '{t}' was removed")
        elif n.max_calls_per_run > o.max_calls_per_run:
            report.add("rate_limit_raised", f"call limit on '{t}' raised from {o.max_calls_per_run} to {n.max_calls_per_run}")
    for prior in o.requires_prior:
        if prior not in n.requires_prior:
            report.add("precondition_removed", f"'{t}' no longer requires '{prior}' first")
