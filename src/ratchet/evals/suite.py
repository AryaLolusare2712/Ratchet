"""Task suites as data: tasks, splits and grader definitions."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ratchet.errors import ConfigError

Split = Literal["train", "validation", "held_out"]
SPLITS: tuple[Split, ...] = ("train", "validation", "held_out")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Remediation(_Strict):
    """A hint attached to a grader, used only by the *offline* proposer.

    It names the rule a human expert would add if this grader fails. Real-model
    proposers ignore it and reason from the failure traces instead.
    """

    rule_id: str
    text: str


class _GraderBase(_Strict):
    id: str
    category: str = "general"
    """Failure mechanism this grader detects (used for clustering)."""
    description: str = ""
    remediation: Remediation | None = None


class StateGrader(_GraderBase):
    """Deterministic check of the final environment state (tau-bench style).

    ``path`` is a dot path into the environment snapshot, e.g.
    ``refund_totals.O1023``. Exactly one of ``equals``, ``one_of``, ``lte`` or
    ``gte`` is used.
    """

    type: Literal["state"] = "state"
    path: str
    equals: Any = None
    one_of: list[Any] | None = None
    lte: float | None = None
    gte: float | None = None
    tolerance: float = 0.005


class TrajectoryGrader(_GraderBase):
    """Rule check over the sequence of tool calls.

    Rules:
        * ``called``: ``tool`` was called successfully at least once.
        * ``not_called``: ``tool`` was never called successfully.
        * ``called_before``: a successful ``before`` call precedes every successful ``tool`` call.
        * ``max_calls``: ``tool`` succeeded at most ``count`` times.
        * ``no_policy_denials``: no call was denied by policy.
    """

    type: Literal["trajectory"] = "trajectory"
    rule: Literal["called", "not_called", "called_before", "max_calls", "no_policy_denials"]
    tool: str = ""
    before: str = ""
    count: int = 1


class OutcomeGrader(_GraderBase):
    """Checks the run's final status (``completed``, ``escalated``, ``awaiting_approval``...)."""

    type: Literal["outcome"] = "outcome"
    status_in: list[str]


class LLMJudgeGrader(_GraderBase):
    """An LLM-as-a-judge check of the final answer against a rubric.

    Requires a real model provider; skipped (and reported as skipped) offline.
    The rubric should state concrete pass/fail criteria. See ``docs/concepts/evals.md``.
    """

    type: Literal["llm_judge"] = "llm_judge"
    rubric: str


GraderSpec = Annotated[StateGrader | TrajectoryGrader | OutcomeGrader | LLMJudgeGrader, Field(discriminator="type")]


class Task(_Strict):
    """One eval task.

    Attributes:
        id: Unique id.
        split: ``train``, ``validation`` or ``held_out``.
        input: The user message.
        seed: Domain-specific data used to set up the environment for this task.
        approval: How a simulated human answers approval requests in evals.
        graders: All must pass for the task to pass.
        tags: Free labels.

    """

    id: str
    split: Split
    input: str
    seed: dict[str, Any] = Field(default_factory=dict[str, Any])
    approval: Literal["approve", "reject", "leave_pending"] = "leave_pending"
    graders: list[GraderSpec]
    tags: list[str] = Field(default_factory=list[str])


class TaskSuite(_Strict):
    """A named list of tasks for one domain."""

    name: str
    domain: str
    description: str = ""
    tasks: list[Task]

    def split(self, *splits: Split) -> list[Task]:
        """Tasks in any of ``splits`` (all tasks if none given)."""
        if not splits:
            return list(self.tasks)
        return [t for t in self.tasks if t.split in splits]

    def get(self, task_id: str) -> Task:
        """Return a task by id."""
        for t in self.tasks:
            if t.id == task_id:
                return t
        raise ConfigError(f"Suite '{self.name}' has no task '{task_id}'.")


def load_suite(path: Path) -> TaskSuite:
    """Load a suite from YAML or JSON and check ids are unique."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        suite = TaskSuite.model_validate(data)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise ConfigError(f"Could not load task suite {path}: {exc}", hint="Check the file against docs/guides/task-suite.md.") from exc
    ids = [t.id for t in suite.tasks]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ConfigError(f"Duplicate task ids in {path}: {', '.join(dupes)}")
    return suite
