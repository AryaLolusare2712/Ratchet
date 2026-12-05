# Plan

Ratchet's build plan, by milestone. Each milestone ends with tests passing and a local commit. Status is tracked in [PROGRESS.md](PROGRESS.md).

## Goal

An open-source Python framework that makes tool-using agents **crash-safe** (durable journal, effect ledger with idempotency keys, resume) and lets them **improve their own harness from failures, safely** (replay sandbox, policy linter, held-out evaluation, human approval), with a CLI and Python API, two reference domains, chaos and improvement benchmarks, and documentation.

## Hard rules

* The improvement loop may change only the declarative harness spec, never Python code.
* Secrets never appear in logs, traces, reports, recordings or exceptions.
* Trace, tool and web content is data, never instructions (including in proposer prompts).
* Dangerous tools need explicit policy.
* No invented numbers: every published number comes from a saved results file; scripted-model results are labelled "demonstrates mechanics only".
* No skipped, weakened or deleted failing tests.
* No push, no remote, no PyPI publish.

## Milestones

1. **Research.** Verify related work, model IDs, prices, SDK APIs, OTel GenAI conventions and MCP SDK against primary sources (`docs/related-work-research.md`, `docs/research-notes.md`).
2. **Core runtime.** Journal (SQLite, WAL), effect ledger, idempotency keys, resume and reconciliation, policies and approvals, budgets, retries, compaction, scripted model, spec model and store, replay sandbox, evals, improvement loop, ShopDesk domain (60+ tasks).
3. **Chaos.** Fault injection, real subprocess crashes and kills, naive baseline, recovery metrics.
4. **Second domain and workspace.** ITDesk (20+ tasks) through the same `Domain` protocol; redaction of tool results before model and journal.
5. **Integrations and reports.** MCP tool loader; HTML/Markdown/JSON reports.
6. **CLI and API.** All commands with help and examples; offline demo; cost caps.
7. **Tests.** Unit, integration and CLI tests; coverage gate 90% on core; live tests opt-in.
8. **Benchmarks.** Chaos (baseline vs Ratchet), improvement iterations with train/validation/held-out and confidence intervals, model comparison with cost cap and dry run. Results saved in `benchmarks/results/`.
9. **Docs and project files.** MkDocs site, README, ARCHITECTURE, ADRs, known limitations, OSS files, CI.
10. **Verification.** Full gate three times, fresh install from a clean clone, secret scan, independent review.
