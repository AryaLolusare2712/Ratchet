"""Ratchet: a crash-safe runtime for tool-using agents that improves its own harness from failures, safely.

The main entry points:

* :class:`Agent` runs a model with tools on top of a durable journal and an
  effect ledger, so a crashed run can be resumed without repeating side effects.
* :class:`HarnessSpec` is the declarative harness (instructions, rules, tool
  descriptions, policy, budgets) that the improvement loop is allowed to change.
* :class:`Workspace` wires the stores under ``.ratchet/`` together.
* :func:`load_domain` loads a domain (environment, tools, task suite).

Example:
    ```python
    from ratchet import Agent, EffectClass, HarnessSpec, SQLiteJournal, ToolContext, tool

    @tool(effect=EffectClass.IRREVERSIBLE)
    def send_invoice(customer_id: str, ctx: ToolContext) -> dict:
        # The idempotency key makes a retried or resumed call safe.
        return billing.send(customer_id, idempotency_key=ctx.idempotency_key)

    spec = HarnessSpec(name="billing", instructions="You send invoices.")
    agent = Agent(spec=spec, model=model, tools=[send_invoice],
                  journal=SQLiteJournal(".ratchet/ratchet.db"))
    result = agent.run("Send the November invoice to C042")
    ```

"""

from ratchet.config import RatchetSettings, load_settings
from ratchet.core.agent import ESCALATE_TOOL, Agent, RunResult, ToolCallRecord
from ratchet.domain import Domain, Environment, load_domain
from ratchet.errors import (
    ConfigError,
    CostCapExceededError,
    ModelError,
    NonDeterminismError,
    NotFoundError,
    PolicyViolationError,
    RatchetError,
    ReplayDivergedError,
    ReplaySafetyError,
    ToolExecutionError,
)
from ratchet.evals.runner import EvalReport, EvalRunner
from ratchet.evals.suite import Task, TaskSuite, load_suite
from ratchet.journal.store import RunStatus, SQLiteJournal
from ratchet.models.base import Message, ModelProvider, ModelRequest, ModelResponse, ToolCall, Usage
from ratchet.models.budget import BudgetedModel
from ratchet.models.factory import create_provider
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.observe.redact import Redactor
from ratchet.observe.tracer import Tracer
from ratchet.policy.engine import PolicyEngine
from ratchet.policy.linter import lint_change
from ratchet.spec.model import Budgets, HarnessSpec, PolicySpec, Rule, ToolRule, load_spec
from ratchet.spec.store import SpecStore
from ratchet.storage import Database
from ratchet.tools.base import EffectClass, StatusCheckResult, Tool, ToolContext
from ratchet.tools.registry import ToolRegistry, tool
from ratchet.workspace import Workspace

__version__ = "0.1.0"

__all__ = [
    "ESCALATE_TOOL",
    "Agent",
    "BudgetedModel",
    "Budgets",
    "ConfigError",
    "CostCapExceededError",
    "Database",
    "Domain",
    "EffectClass",
    "Environment",
    "EvalReport",
    "EvalRunner",
    "HarnessSpec",
    "Message",
    "ModelError",
    "ModelProvider",
    "ModelRequest",
    "ModelResponse",
    "NonDeterminismError",
    "NotFoundError",
    "PolicyEngine",
    "PolicySpec",
    "PolicyViolationError",
    "RatchetError",
    "RatchetSettings",
    "Redactor",
    "ReplayDivergedError",
    "ReplaySafetyError",
    "Rule",
    "RunResult",
    "RunStatus",
    "SQLiteJournal",
    "ScriptView",
    "ScriptedModel",
    "SpecStore",
    "StatusCheckResult",
    "Task",
    "TaskSuite",
    "Tool",
    "ToolCall",
    "ToolCallRecord",
    "ToolContext",
    "ToolExecutionError",
    "ToolRegistry",
    "ToolRule",
    "Tracer",
    "Usage",
    "Workspace",
    "__version__",
    "create_provider",
    "lint_change",
    "load_domain",
    "load_settings",
    "load_spec",
    "load_suite",
    "tool",
]
