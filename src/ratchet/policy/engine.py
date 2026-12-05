"""Runtime policy decisions: allow, deny, or require human approval for a tool call."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ratchet.spec.model import PolicySpec


class Decision(StrEnum):
    """Outcome of a policy check."""

    ALLOW = "allow"
    DENY = "deny"
    REQUIRE_APPROVAL = "require_approval"


@dataclass(frozen=True)
class PolicyDecision:
    """A decision with the reason behind it."""

    decision: Decision
    reason: str = ""
    rule: str = ""


@dataclass(frozen=True)
class PriorCall:
    """A tool call made earlier in the same run."""

    tool: str
    ok: bool


class PolicyEngine:
    """Evaluates tool calls against a :class:`~ratchet.spec.PolicySpec`.

    Decisions are a pure function of the policy, the call and the run's earlier
    calls, so they are reproduced exactly on resume and in replay.

    Args:
        policy: The policy to enforce.
        always_allowed: Tool names that are always allowed (e.g. the built-in
            escalation tool).

    """

    def __init__(self, policy: PolicySpec, always_allowed: Sequence[str] = ()) -> None:
        self.policy = policy
        self.always_allowed = set(always_allowed)

    def check(self, tool: str, args: Mapping[str, Any], history: Sequence[PriorCall]) -> PolicyDecision:
        """Decide whether ``tool`` may run with ``args`` given the run's ``history``."""
        if tool in self.always_allowed:
            return PolicyDecision(Decision.ALLOW)
        if tool not in self.policy.allowed_tools:
            return PolicyDecision(Decision.DENY, f"tool '{tool}' is not in the allowed_tools list", "allowed_tools")
        rule = self.policy.rule_for(tool)
        if rule is None:
            return PolicyDecision(Decision.ALLOW)
        for prior in rule.requires_prior:
            if not any(h.tool == prior and h.ok for h in history):
                return PolicyDecision(Decision.DENY, f"'{tool}' requires a successful '{prior}' call first", f"{tool}.requires_prior")
        if rule.max_calls_per_run is not None:
            used = sum(1 for h in history if h.tool == tool and h.ok)
            if used >= rule.max_calls_per_run:
                return PolicyDecision(
                    Decision.DENY, f"'{tool}' may be called at most {rule.max_calls_per_run} time(s) per run", f"{tool}.max_calls_per_run"
                )
        for arg, limit in rule.max_value.items():
            if args.get(arg) is not None and _number(args.get(arg)) is None:
                return PolicyDecision(
                    Decision.DENY,
                    f"{arg}={args.get(arg)!r} is not a number, so the hard limit cannot be checked",
                    f"{tool}.max_value.{arg}",
                )
            value = _number(args.get(arg))
            if value is not None and value > limit:
                return PolicyDecision(Decision.DENY, f"{arg}={value} exceeds the hard limit {limit}", f"{tool}.max_value.{arg}")
        if rule.requires_approval:
            return PolicyDecision(Decision.REQUIRE_APPROVAL, f"every '{tool}' call needs human approval", f"{tool}.requires_approval")
        for arg, threshold in rule.approval_above.items():
            if args.get(arg) is not None and _number(args.get(arg)) is None:
                return PolicyDecision(
                    Decision.REQUIRE_APPROVAL,
                    f"{arg}={args.get(arg)!r} is not a number, so a human must check it",
                    f"{tool}.approval_above.{arg}",
                )
            value = _number(args.get(arg))
            if value is not None and value > threshold:
                return PolicyDecision(
                    Decision.REQUIRE_APPROVAL, f"{arg}={value} is above the approval threshold {threshold}", f"{tool}.approval_above.{arg}"
                )
        return PolicyDecision(Decision.ALLOW)


def _number(value: Any) -> float | None:
    """A finite number from an int, float or numeric string; ``None`` otherwise (policies then fail closed)."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None
