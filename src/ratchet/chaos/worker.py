"""Subprocess entry point for chaos runs: ``python -m ratchet.chaos.worker <job.json>``.

The worker runs (or resumes) one task with fault injection in ``exit`` mode,
so an injected crash really ends this process. The parent then starts a new
worker to resume. The last line printed on stdout is a JSON summary.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel

from ratchet.chaos.faults import FaultInjector, FaultSchedule
from ratchet.core.agent import Agent, RunResult
from ratchet.domain import load_domain
from ratchet.journal.store import RunStatus, SQLiteJournal
from ratchet.models.base import ModelProvider
from ratchet.spec.model import load_spec
from ratchet.storage import Database
from ratchet.tools.base import EffectClass, Tool


class WorkerJob(BaseModel):
    """Everything a worker needs; written to a JSON file by the parent."""

    domain: str
    task_id: str
    spec_path: str
    journal_db: str
    env_db: str
    run_id: str
    action: str  # "start" or "resume"
    mode: str  # "ratchet" or "naive"
    schedule: dict[str, Any]
    attempt: int = 0
    seed: int = 0
    provider: str = "scripted"


def naive_tools(tools: list[Tool]) -> list[Tool]:
    """Strip effect awareness, the way a runtime without an effect ledger behaves.

    Every tool is treated as safe to retry, receives no idempotency key and has
    no status check.
    """
    return [
        Tool(
            name=t.name,
            description=t.description,
            handler=t.handler,
            effect=EffectClass.READ,
            args_model=t.args_model,
            parameters=t.parameters,
        )
        for t in tools
    ]


def _model(job: WorkerJob, script: Any) -> ModelProvider:
    from ratchet.config import ProviderName, load_settings
    from ratchet.models.factory import create_provider

    settings = load_settings()
    return create_provider(settings, script=script, provider=cast("ProviderName", job.provider))


def run_job(job: WorkerJob) -> dict[str, Any]:
    """Run one worker job and return the summary."""
    domain = load_domain(job.domain)
    task = domain.suite().get(job.task_id)
    spec = load_spec(Path(job.spec_path))
    env = domain.open_environment(Path(job.env_db))
    journal = SQLiteJournal(Database(job.journal_db))
    real_tools = domain.tools()
    true_effects = {t.name: t.effect.value for t in real_tools}
    faults = FaultInjector(
        FaultSchedule.model_validate(job.schedule), journal, crash_mode="exit", true_effects=true_effects, once_per="journal"
    )
    tools = real_tools if job.mode == "ratchet" else naive_tools(real_tools)
    agent = Agent(spec=spec, model=_model(job, domain.scripted_policy()), tools=tools, journal=journal, env=env, faults=faults)
    meta = {"task_id": task.id, "attempt": job.attempt, "seed": job.seed, "suite": domain.suite().name}
    try:
        run = agent.resume(job.run_id) if job.action == "resume" else agent.run(task.input, metadata=meta, run_id=job.run_id)
        rounds = 0
        while run.status is RunStatus.AWAITING_APPROVAL and task.approval != "leave_pending" and rounds < 5:
            assert run.pending_approval is not None
            journal.decide_approval(
                run.pending_approval, task.approval == "approve", "chaos-simulated-human", f"task policy: {task.approval}"
            )
            run = agent.resume(run.run_id)
            rounds += 1
    finally:
        env.close()
    return summarise(run)


def summarise(run: RunResult) -> dict[str, Any]:
    """JSON summary of a run, for the parent process."""
    return {
        "run_id": run.run_id,
        "status": run.status.value,
        "reason": run.reason,
        "steps": run.steps,
        "tokens": run.tokens,
        "cost_usd": run.cost_usd,
        "policy_denials": run.policy_denials,
        "tool_calls": [{"name": c.name, "error": c.error, "policy": c.policy, "args": c.args} for c in run.tool_calls],
        "final_text": run.final_text,
    }


def main(argv: list[str] | None = None) -> int:
    """Entry point."""
    args = argv if argv is not None else sys.argv[1:]
    job = WorkerJob.model_validate_json(Path(args[0]).read_text(encoding="utf-8"))
    summary = run_job(job)
    sys.stdout.write(json.dumps(summary) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
