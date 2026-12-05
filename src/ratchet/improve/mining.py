"""Failure mining: turn failed eval attempts on the train split into failure records."""

from __future__ import annotations

from dataclasses import dataclass, field

from ratchet.evals.runner import EvalReport
from ratchet.evals.suite import TaskSuite


@dataclass
class FailureRecord:
    """One failed attempt, reduced to what the proposer needs."""

    task_id: str
    attempt: int
    run_id: str
    categories: list[str]
    grader_ids: list[str]
    messages: list[str]
    status: str
    reason: str
    tool_sequence: list[str]
    tool_errors: list[str]
    task_input: str
    remediations: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])

    def text(self) -> str:
        """Text used for clustering (numbers and ids are stripped by the embedder).

        Failure categories are repeated so they outweigh the boilerplate that
        grader messages share ("... status was 'closed', expected ...").
        """
        parts = [*self.categories * 3, *self.grader_ids, *self.messages, self.status, *self.tool_errors]
        return " ".join(parts)


def mine_failures(report: EvalReport, suite: TaskSuite) -> list[FailureRecord]:
    """Collect failed attempts from the **train** split only.

    Validation and held-out attempts are never mined: the proposer must not see
    the data used to accept or to measure transfer.
    """
    out: list[FailureRecord] = []
    for a in report.attempts:
        if a.split != "train" or a.passed:
            continue
        task = suite.get(a.task_id)
        failed = a.failed_graders
        rem: list[tuple[str, str]] = []
        failed_ids = {g.grader_id for g in failed}
        for g in task.graders:
            if g.id in failed_ids and g.remediation is not None:
                rem.append((g.remediation.rule_id, g.remediation.text))
        out.append(
            FailureRecord(
                task_id=a.task_id,
                attempt=a.attempt,
                run_id=a.run_id,
                categories=sorted({g.category for g in failed}) or ([a.status] if a.diverged else ["unknown"]),
                grader_ids=[g.grader_id for g in failed],
                messages=[g.message for g in failed],
                status=a.status,
                reason=a.reason,
                tool_sequence=a.tool_sequence,
                tool_errors=a.tool_errors,
                task_input=task.input,
                remediations=rem,
            )
        )
    return out
