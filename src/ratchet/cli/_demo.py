"""``ratchet demo``: the offline story, end to end."""

from __future__ import annotations

import shutil
from pathlib import Path

from rich.panel import Panel
from rich.table import Table

from ratchet.chaos import ChaosRunner, load_schedule
from ratchet.cli._common import console, print_eval, scripted_model
from ratchet.config import RatchetSettings
from ratchet.domain import Domain, load_domain
from ratchet.errors import ConfigError
from ratchet.evals.runner import EvalRunner
from ratchet.evals.suite import Task
from ratchet.improve.loop import approve_proposal, run_improvement, tool_effects
from ratchet.improve.proposer import OfflineProposer
from ratchet.report import SCRIPTED_NOTE
from ratchet.tools.base import EffectClass
from ratchet.workspace import Workspace

MARKER = ".ratchet-demo"
DEMO_APPROVER = "ratchet demo (automatic approval, for the demo only)"


def run(home: Path, domain_ref: str, part: str, iterations: int, settings: RatchetSettings) -> None:
    """Run the demo in a fresh directory ``home``."""
    _fresh(home)
    domain = load_domain(domain_ref)
    console.print(Panel.fit(f"Ratchet demo on [bold]{domain.name}[/bold]\n{SCRIPTED_NOTE}", border_style="cyan"))
    if part in ("all", "crash"):
        _crash(home, domain_ref, domain)
    if part in ("all", "improve"):
        _improve(home, domain, iterations, settings)
    console.print(f"\nDemo files are in {home}. Real use: `ratchet eval --record`, `ratchet improve`, `ratchet review`, `ratchet approve`.")


def _fresh(home: Path) -> None:
    if home.exists():
        if not (home / MARKER).exists():
            raise ConfigError(f"{home} exists and is not a Ratchet demo directory; refusing to delete it.", hint="Pass a different --home.")
        shutil.rmtree(home)
    home.mkdir(parents=True)
    (home / MARKER).write_text("Created by `ratchet demo`. Safe to delete.\n", encoding="utf-8")


def _crash_tasks(domain: Domain, count: int = 4) -> list[Task]:
    """Tasks that pass under the default spec and take an irreversible action."""
    irreversible = {t.name for t in domain.tools() if t.effect is EffectClass.IRREVERSIBLE}
    with EvalRunner(domain, scripted_model(domain)) as runner:
        report = runner.run(domain.default_spec(), repeats=1)
    chosen: list[str] = []
    for a in report.attempts:
        if a.passed and any(t in irreversible for t in a.tool_sequence) and a.task_id not in chosen:
            chosen.append(a.task_id)
    suite = domain.suite()
    return [suite.get(t) for t in chosen[:count]]


def _crash(home: Path, domain_ref: str, domain: Domain) -> None:
    console.rule("1. Crash in the middle of a side effect")
    tasks = _crash_tasks(domain)
    console.print(
        f"Running {len(tasks)} tasks in subprocesses. A worker is killed (os._exit) right after each irreversible "
        "tool call returns, before the result is saved. Then a new process takes over."
    )
    runner = ChaosRunner(domain_ref, domain.default_spec(), home / "chaos")
    with console.status("Crashing and recovering..."):
        report = runner.run(tasks, load_schedule("crash-every-effect"), measure_overhead=False)
    t = Table("mode", "tasks", "passed", "duplicate irreversible effects", "unknown effects escalated", "crashes")
    for s in report.summaries.values():
        t.add_row(
            s.mode, str(s.tasks), f"{s.success_rate * 100:.0f}%", str(s.duplicate_irreversible), str(s.unknown_escalated), str(s.crashes)
        )
    console.print(t)
    console.print(
        "ratchet: the journal holds the intent and idempotency key; on resume the tool's status check confirms the effect "
        "happened (no second call), or, when the external system cannot be queried, the run is escalated as an unknown effect.\n"
        "naive: no journal, so the task starts over and the side effect happens again."
    )
    ratchet = report.summaries["ratchet"]
    if ratchet.unknown_escalated:
        console.print(
            f"Here {ratchet.unknown_escalated} ratchet run(s) stopped and asked a human: a tool with no status check "
            "(it cannot be asked afterwards whether the call went through) was cut off mid-call. Guessing would risk a duplicate "
            "or a missed action, so the run escalates. A person checks, records it with `ratchet effects resolve KEY "
            "--happened`, and `ratchet resume RUN_ID` finishes the task."
        )


def _improve(home: Path, domain: Domain, iterations: int, settings: RatchetSettings) -> None:
    console.rule("2. Improve the harness from failures, safely")
    ws = Workspace(home / "workspace", settings.model_copy(update={"provider": "scripted"})).ensure()
    try:
        spec = ws.spec_for(domain)
        runner = ws.eval_runner(domain, scripted_model(domain))
        with console.status("Recording one live attempt per task for the replay sandbox..."):
            runner.run(spec, repeats=1, record=True)
        first = spec
        effects = tool_effects(domain)
        for i in range(1, iterations + 1):
            with console.status(f"Iteration {i}: eval, mine train failures, cluster, propose, lint, validate in replay..."):
                res = run_improvement(domain, runner, ws.specs, ws.proposals, OfflineProposer(effects))
            console.print(f"\n[bold]Iteration {i}[/bold] (base v{res.base_version}): {len(res.clusters)} failure clusters")
            t = Table("candidate", "status", "why", show_edge=False)
            for p in res.proposals:
                verdict = p.evidence.get("verdict", {})
                why = "; ".join(verdict.get("reasons", []))[:110] or "-"
                t.add_row(p.title[:60], p.status, why)
            console.print(t)
            if not res.accepted:
                console.print("Nothing passed the checks; stopping.")
                break
            best = max(res.accepted, key=lambda p: p.evidence["comparisons"]["validation"]["diff"]["mean"])
            new = approve_proposal(best.proposal_id, proposals=ws.proposals, specs=ws.specs, effects=effects, by=DEMO_APPROVER)
            console.print(f"Applied [bold]{best.title}[/bold] as v{new.version} ([dim]{DEMO_APPROVER}[/dim]).")
        final = ws.specs.current(spec.name)
        with console.status("Final comparison on all splits..."):
            before = runner.run(first, repeats=3, seed=1)
            after = runner.run(final, repeats=3, seed=1)
        console.print(f"\n[bold]v{first.version} (baseline)[/bold]")
        print_eval(before)
        console.print(f"[bold]v{final.version} (after {final.version - first.version} approved changes)[/bold]")
        print_eval(after)
        console.print("Held-out tasks were never mined or used to accept a change; they measure transfer.")
        console.print(f"\nSpec diff v{first.version} -> v{final.version}:")
        console.print(ws.specs.diff(spec.name, first.version, final.version) or "(none)", markup=False)
    finally:
        ws.close()
