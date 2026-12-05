# Changelog

All notable changes are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## Unreleased

### Fixed

* Resume no longer re-executes an irreversible effect more than once after a human marks it "did not happen" and the re-execution crashes.
* Concurrent resumes of the same run: only the process that journals a tool intent executes it; the other escalates.
* Policy limits fail closed on non-numeric arguments.
* Proposer and cluster-label prompts neutralise angle brackets in untrusted text; the proposer tolerates malformed JSON.
* Run status, CLI tables and OTLP header values are redacted.
* Overriding the linter requires a written reason.

## 0.1.0 - 2026-12-05

First public version (alpha).

### Added

- Journaled agent runtime: intent/result journal in SQLite (WAL, `synchronous=FULL`), effect ledger with deterministic idempotency keys, resume with reconciliation by effect class, status checks, escalation of unknown irreversible effects, human approvals, budgets, retries, deterministic context compaction.
- Declarative harness spec with typed changes, versioned store, diff and rollback.
- Runtime policy engine and a policy linter that rejects safety weakenings unless a named human overrides.
- Evals: task suites as data, state/trajectory/outcome/LLM-judge graders, pass@k, pass^k, bootstrap confidence intervals, paired comparisons.
- Record/replay sandbox with simulator fallback and a hard guard against real tool calls.
- Improvement loop: train-only failure mining, clustering, offline and LLM proposers, replay validation with an accept rule and regression set, proposals with evidence, human approve/reject.
- Chaos testing in real subprocesses with crash, kill, timeout, rate-limit, 5xx, malformed-output, model-error and slowness faults, against a naive restart baseline.
- Providers: Anthropic, OpenAI, Gemini, OpenAI-compatible, scripted; cost accounting and caps.
- Tracing with OpenTelemetry GenAI attribute names, local trace store, optional OTel/Langfuse export; redaction everywhere.
- MCP tool loading; self-contained HTML/Markdown/JSON reports.
- Reference domains ShopDesk (66 tasks) and ITDesk (29 tasks).
- CLI: `init`, `doctor`, `run`, `resume`, `runs`, `eval`, `replay`, `chaos`, `improve`, `review`, `approve`, `reject`, `rollback`, `spec`, `approvals`, `effects`, `traces`, `report`, `demo`.
- Benchmarks (chaos, improvement, model comparison) with results saved in `benchmarks/results/`.

