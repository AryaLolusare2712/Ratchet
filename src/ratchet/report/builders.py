"""Build report documents for evals, chaos runs and improvement proposals."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from ratchet.chaos.runner import ChaosReport
from ratchet.evals.metrics import Interval
from ratchet.evals.runner import EvalReport
from ratchet.improve.store import ProposalRecord
from ratchet.observe.redact import NULL_REDACTOR, Redactor
from ratchet.report.document import Bullets, Code, Document, Heading, Para, Table

ReportFormat = Literal["html", "md", "json"]

SCRIPTED_NOTE = "Scripted model: these numbers demonstrate Ratchet's mechanics only. They are not a measurement of any real model."


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.1f}%"


def _ci(d: Interval | dict[str, float]) -> str:
    if isinstance(d, Interval):
        return d.fmt()
    return Interval(d["mean"], d["low"], d["high"]).fmt()


def eval_document(report: EvalReport, max_failures: int = 40) -> Document:
    """An eval report: per-split reliability metrics and the failed attempts."""
    doc = Document(f"Eval: {report.suite} with {report.spec_name} v{report.spec_version}")
    if report.provider == "scripted":
        doc.add(Para(SCRIPTED_NOTE, note=True))
    doc.add(
        Table(
            ["eval id", "provider", "model", "mode", "repeats", "seed", "created"],
            [[report.eval_id, report.provider, report.model, report.mode, report.repeats, report.seed, report.created_at]],
        ),
        Heading("Reliability by split"),
        Para(
            "success = mean per-task pass rate with a 95% bootstrap interval over tasks. pass@k = chance at least one of k "
            "attempts passes; pass^k = chance all k pass (the number that matters for agents that act)."
        ),
    )
    rows: list[list[Any]] = []
    for split, m in report.metrics.items():
        k = max(m.pass_hat_k) if m.pass_hat_k else 1
        rows.append(
            [
                split,
                m.tasks,
                m.attempts,
                _ci(m.success),
                _pct(m.pass_at_k.get(k)),
                _pct(m.pass_hat_k.get(k)),
                f"{m.mean_tokens:.0f}",
                f"${m.mean_cost_usd:.4f}",
                _pct(m.escalation_rate),
                f"{m.policy_denials_per_attempt:.2f}",
                f"{m.diverged} ({_ci(m.diverged_rate)})",
            ]
        )
    doc.add(
        Table(
            ["split", "tasks", "attempts", "success [95% CI]", "pass@k", "pass^k", "tokens", "cost", "escalated", "denials", "diverged"],
            rows,
        )
    )
    failed = [a for a in report.attempts if not a.passed]
    doc.add(Heading(f"Failed attempts ({len(failed)})"))
    if not failed:
        doc.add(Para("None."))
    else:
        frows = [
            [a.task_id, a.split, a.attempt, a.status, "; ".join(g.message for g in a.grades if not g.passed) or a.reason or a.divergence]
            for a in failed[:max_failures]
        ]
        doc.add(Table(["task", "split", "attempt", "status", "why"], frows))
        if len(failed) > max_failures:
            doc.add(Para(f"... and {len(failed) - max_failures} more (see the JSON report)."))
    return doc


def chaos_document(report: ChaosReport) -> Document:
    """A chaos report: Ratchet vs the naive baseline under the same faults."""
    doc = Document(f"Chaos: {report.domain} under '{report.schedule}' (seed {report.seed})")
    doc.add(
        Para(
            SCRIPTED_NOTE + " Faults are real: injected crashes end the worker process with os._exit and kills use Popen.kill.", note=True
        ),
        Para(
            "ratchet = journaled runtime that resumes the same run. naive = no journal, no idempotency keys, no status checks: "
            "after a crash it starts the task again. Both act on an environment that survives the crash."
        ),
        Heading("Summary"),
    )
    rows: list[list[Any]] = []
    for s in report.summaries.values():
        rows.append(
            [
                s.mode,
                s.tasks,
                _pct(s.completion_rate),
                _pct(s.success_rate),
                f"{_pct(s.recovery_rate)} of {s.recoverable_tasks}",
                s.duplicate_irreversible,
                s.unknown_escalated,
                f"{s.crashes}/{s.kills}/{s.outages}",
                "-" if s.extra_tokens_pct is None else f"{s.extra_tokens_pct:+.1f}%",
                "-" if s.extra_wall_pct is None else f"{s.extra_wall_pct:+.1f}%",
            ]
        )
    doc.add(
        Table(
            [
                "mode",
                "tasks",
                "completed",
                "succeeded",
                "recovered",
                "duplicate irreversible effects",
                "unknown effects escalated",
                "crashes/kills/outages",
                "extra tokens",
                "extra time",
            ],
            rows,
        ),
        Para(
            "recovered = share of tasks that were hit by a fault and pass without faults, which still passed. Extra tokens and time "
            "are relative to the same tasks run without faults in the same mode."
        ),
        Heading("Per task"),
        Table(
            ["task", "mode", "processes", "status", "passed", "duplicates", "faults", "tokens", "why"],
            [
                [
                    r.task_id,
                    r.mode,
                    r.processes,
                    r.final_status,
                    r.passed,
                    r.duplicate_irreversible,
                    r.faults_fired,
                    r.tokens,
                    "; ".join(r.failed_checks),
                ]
                for r in report.results
            ],
        ),
    )
    return doc


def proposal_document(p: ProposalRecord) -> Document:
    """Everything a reviewer needs to decide on one proposal."""
    ev = p.evidence
    doc = Document(f"Proposal {p.proposal_id}: {p.title}")
    if ev.get("model", {}).get("provider") == "scripted":
        doc.add(Para(SCRIPTED_NOTE, note=True))
    doc.add(
        Table(
            ["status", "kind", "spec", "suite", "created", "decided by"],
            [[p.status, p.kind, f"{p.spec_name} v{p.base_version}", p.suite, p.created_at, p.decided_by or "-"]],
        )
    )
    cluster = ev.get("cluster") or {}
    if cluster:
        doc.add(
            Heading("Failure cluster"),
            Para(
                f"{cluster.get('name', '')}: {cluster.get('count', 0)} failed attempts on tasks {', '.join(cluster.get('task_ids', []))}."
            ),
        )
        doc.add(Para("Examples (untrusted data from traces):"))
        doc.add(
            Bullets(
                [f"{x['task_id']}: tools {' > '.join(x['tools'])}; failed: {'; '.join(x['failed'])}" for x in cluster.get("examples", [])]
            )
        )
    doc.add(Heading("Change"), Bullets(ev.get("candidate", {}).get("changes", [])))
    if p.diff:
        doc.add(Code(p.diff, "diff"))
    verdict = ev.get("verdict", {})
    doc.add(Heading("Verdict"), Para(("Accepted by automatic checks" if verdict.get("accepted") else "Rejected by automatic checks") + "."))
    if verdict.get("reasons"):
        doc.add(Bullets(verdict["reasons"]))
    if verdict.get("lint"):
        doc.add(Heading("Policy linter", 3), Bullets([f"{f['code']}: {f['message']}" for f in verdict["lint"]]))
    comps: dict[str, Any] = dict(ev.get("comparisons") or {})
    if ev.get("held_out"):
        comps["held_out"] = ev["held_out"]
    if comps:
        doc.add(
            Heading("Evidence (replay sandbox)"),
            Table(
                ["split", "tasks", "before", "after", "difference [CI]", "pass^k before -> after", "tokens before -> after", "diverged"],
                [
                    [
                        name,
                        c["tasks"],
                        _ci(c["before"]),
                        _ci(c["after"]),
                        _ci(c["diff"]),
                        f"{_pct(c['pass_hat_k_before'])} -> {_pct(c['pass_hat_k_after'])}",
                        f"{c['tokens_before']:.0f} -> {c['tokens_after']:.0f}",
                        f"{c['diverged_before']} -> {c['diverged_after']}",
                    ]
                    for name, c in comps.items()
                ],
            ),
            Para("held_out is measured once, after acceptance, and never used to decide."),
        )
    if verdict.get("regressions"):
        doc.add(Heading("Regressions", 3), Bullets(verdict["regressions"]))
    return doc


def write_report(doc: Document, data: Any, path: Path, fmt: ReportFormat | None = None, redactor: Redactor = NULL_REDACTOR) -> Path:
    """Write ``doc`` as HTML/Markdown, or ``data`` as JSON, chosen by ``fmt`` or the file extension."""
    fmt = fmt or _fmt_from_suffix(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "html":
        text = doc.to_html(redactor)
    elif fmt == "md":
        text = doc.to_markdown(redactor)
    else:
        text = json.dumps(redactor.data(data), indent=2, default=str) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _fmt_from_suffix(path: Path) -> ReportFormat:
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        return "html"
    if suffix in (".md", ".markdown"):
        return "md"
    return "json"
