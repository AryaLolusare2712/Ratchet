# Ratchet

**A crash-safe runtime for tool-using AI agents that improves its own harness from failures, safely.**

Agents that take real actions break in two ways:

* **The process dies** (or the model API returns 429, or a tool times out) in the middle of a refund. A typical agent loop starts over and refunds the customer twice.
* **The harness is wrong.** The instructions miss a policy edge case or the tool policy is too loose, and the same mistake repeats until someone notices.

Ratchet handles the first with a **durable journal and an effect ledger**: every model and tool call is journaled before and after it runs, side effects carry deterministic idempotency keys, and a resumed run never repeats completed work. When it cannot tell whether an irreversible call happened, it asks a human instead of guessing.

It handles the second with an **improvement loop that only moves forward**. It mines failures, proposes changes to a declarative harness spec (never to code), lints them for safety, validates them in a record/replay sandbox with confidence intervals and a regression set, and applies them only after a human approves.

> Status: alpha (0.1.0). Everything runs offline with a deterministic scripted model. **No real-model run has been executed for this release**; see [Benchmarks](#benchmarks) and [known limitations](docs/known-limitations.md).

## Quick start (offline, no keys)

```bash
uv sync                      # Python 3.11+
uv run ratchet doctor
uv run ratchet demo          # crash recovery vs naive restart, then improvement iterations
```

Step by step:

```bash
uv run ratchet init                                   # workspace + spec v1 (ShopDesk)
uv run ratchet run --task sd-001-simple               # one journaled run
uv run ratchet eval --record --repeats 3              # success, pass@k, pass^k with 95% CIs; record traces
uv run ratchet improve                                # mine train failures -> propose -> lint -> validate in replay
uv run ratchet review                                 # proposals with evidence
uv run ratchet approve prop_... --reason "matches the refund policy"
uv run ratchet rollback --to 1                        # any time; history is kept
uv run ratchet chaos --tasks 10                       # real subprocess crashes vs naive restart
```

Add `-d itdesk` to any command for the second domain.

## With real models

```bash
cp .env.example .env                                  # add ANTHROPIC_API_KEY, OPENAI_API_KEY or GEMINI_API_KEY
uv sync --extra anthropic                             # or openai, gemini, all
uv run ratchet doctor
uv run ratchet run --task sd-001-simple --provider anthropic --max-cost 0.10
uv run ratchet eval --provider anthropic --split held_out --repeats 3 --max-cost 1.00
uv run ratchet eval --provider anthropic --record --repeats 1 --max-cost 1.00
uv run ratchet improve --provider anthropic --proposer llm --max-cost 2.00
uv run python benchmarks/model_comparison.py --dry-run          # cost estimate, no calls
uv run python benchmarks/model_comparison.py --domain itdesk --split held_out --repeats 3 --max-cost 2
```

Every real-model command is capped by `--max-cost` (default `RATCHET_MAX_COST_USD` = 2 USD). Defaults are each vendor's cheapest current model as of 2026-12-05: `claude-haiku-5-5`, `gpt-6-luna`, `gemini-3.5-flash-lite` ([research notes](docs/research-notes.md)). Any OpenAI-compatible endpoint (Ollama, vLLM) works with `--provider openai_compatible`.

## Wrap your own agent

```python
from ratchet import Agent, EffectClass, HarnessSpec, PolicySpec, SQLiteJournal, ToolContext, create_provider, load_settings, tool


@tool(effect=EffectClass.IRREVERSIBLE, status_check=invoice_status)
def send_invoice(customer_id: str, amount: float, ctx: ToolContext) -> dict:
    """Send an invoice."""
    return billing.send(customer_id, amount, idempotency_key=ctx.idempotency_key)


spec = HarnessSpec(name="billing", instructions="You send invoices.", policy=PolicySpec(allowed_tools=["send_invoice"]))
agent = Agent(spec=spec, model=create_provider(load_settings()), tools=[send_invoice], journal=SQLiteJournal(".ratchet/ratchet.db"))
result = agent.run("Invoice customer C042 for their open balance.")
# after a crash, from any process:
agent.resume(result.run_id)
```

Runnable version: [`examples/wrap_existing_agent.py`](examples/wrap_existing_agent.py). Guide: [docs/guides/wrap-existing-agent.md](docs/guides/wrap-existing-agent.md).

## How it works

* **Journal and effect ledger.** Intent before, result after, in SQLite (WAL, fsync on commit). Resume answers completed steps from the journal. An interrupted step is reconciled by effect class: reads and idempotent writes re-run (same key); irreversible calls are checked with the tool's status check, or escalated to a human if there is none. [More](docs/concepts/journal-and-effects.md)
* **Policy.** Tools must be explicitly allowed; irreversible tools can be capped, gated behind human approval and ordered. [More](docs/concepts/policy.md)
* **Harness spec.** Instructions, rules, tool descriptions, examples, context, retry, budgets and policy in one YAML file, versioned, diffable and roll-backable. It is the only thing the improvement loop can change. [More](docs/concepts/harness-spec.md)
* **Replay sandbox.** Candidates are evaluated against recordings, with a simulator fallback and a hard guard that refuses real tool calls. [More](docs/concepts/replay.md)
* **Improvement loop.** Train-only mining, validation-only decisions with a paired bootstrap test, a growing regression set, held-out for reporting only, a safety linter, and human approval. [More](docs/concepts/improvement-loop.md)
* **Observability.** OpenTelemetry GenAI span names and attributes stored locally, optional export to Langfuse, Phoenix or any OTLP backend; secrets are redacted in traces, reports, run status, CLI output and model prompts (journaled tool arguments are kept verbatim so resume can reproduce the call; see [known limitations](docs/known-limitations.md)). [More](docs/guides/observability.md)

Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). Decisions: [docs/adr](docs/adr/index.md).

## Benchmarks

> **Scripted model, demonstrates mechanics only.** Every number below comes from a run of the deterministic scripted model, saved in [`benchmarks/results/`](benchmarks/results/) with the command, commit and platform. They show that the machinery works; they are not a measurement of any real model. **No real-model run was executed** (no API keys were available). The commands to reproduce with real models are at the end of this section. Details: [docs/benchmarks.md](docs/benchmarks.md).

**Chaos: Ratchet vs a naive restart-from-scratch loop** ([`chaos.md`](benchmarks/results/chaos.md); real subprocesses, seeds 0-2; 48 task runs per ShopDesk configuration, 18 per ITDesk configuration):

| Domain | Faults | Duplicate irreversible effects (ratchet / naive) | Succeeded (ratchet / naive) | Passed or handed to a human (ratchet / naive) |
|---|---|---|---|---|
| ShopDesk | crash after every irreversible call | **0** / 48 | 100.0% / 0.0% | 100.0% / 0.0% |
| ShopDesk | mixed faults | **0** / 71 | 100.0% / 10.4% | 100.0% / 10.4% |
| ShopDesk | external kills | **0** / 39 | 100.0% / 18.8% | 100.0% / 18.8% |
| ITDesk | crash after every irreversible call | **0** / 18 | 0.0% / 0.0% | 100.0% / 0.0% |
| ITDesk | mixed faults | **0** / 22 | 27.8% / 11.1% | 100.0% / 11.1% |
| ITDesk | external kills | **0** / 9 | 100.0% / 0.0% | 100.0% / 0.0% |

ITDesk's SMS gateway can neither deduplicate nor be asked whether a message went out, so when a crash interrupts it Ratchet hands the run to a human (18 escalations in the crash-after-every-call configuration, 13 in the mixed one) instead of guessing. On ShopDesk, Ratchet's recovery used +0% extra tokens versus its fault-free reference (the naive loop: +73% to +128%).

**Improvement iterations** ([`improve.md`](benchmarks/results/improve.md); offline proposer; changes approved automatically *for the benchmark only*; 5 attempts per task; 95% bootstrap intervals over tasks):

| Domain | Version | Held-out success | Held-out change vs baseline (paired 95% CI) |
|---|---|---|---|
| ShopDesk (19 held-out tasks) | v1 baseline | 36.8% [15.8, 57.9] | |
| | v2 | 47.4% [26.3, 68.4] | +10.5 pts [+0.0, +26.3] |
| | v3 | 63.2% [42.1, 84.2] | +26.3 pts [+10.5, +47.4] |
| | v4 (no further candidate accepted) | 73.7% [52.6, 94.7] | +36.8 pts [+15.8, +57.9] |
| ITDesk (9 held-out tasks) | v1 baseline | 22.2% [0.0, 55.6] | |
| | v2 (no further candidate accepted) | 77.8% [44.4, 100.0] | +55.6 pts [+22.2, +88.9] |

Along the way the gates auto-rejected candidates for: a safety weakening caught by the linter (1), regressions on the regression set (4), and no significant validation gain (15). The offline proposer's targeted fixes come from remediation hints written by the suite author, so this shows the **gating works**, not that a harness discovers its own fixes. Intervals are wide because the suites are small.

**Model comparison:** not run (no keys). The dry run ([`model_comparison_dry_run.md`](benchmarks/results/model_comparison_dry_run.md)) estimates about $0.08 per provider for `claude-haiku-5-5` and `gpt-6-luna` and $0.34 for `gemini-3.5-flash-lite` on ITDesk held-out with 3 attempts per task. These are estimates, not results.

Reproduce with real models:

```bash
uv sync --all-extras && cp .env.example .env     # then add your keys
uv run python benchmarks/model_comparison.py --dry-run
uv run python benchmarks/model_comparison.py --domain itdesk --split held_out --repeats 3 --max-cost 2
uv run python benchmarks/improve_benchmark.py --proposer llm --provider anthropic --max-cost 3 --name improve_anthropic
```

## Documentation

`uv sync --group docs && uv run mkdocs serve`, or read [docs/](docs/index.md) directly: getting started, concepts, guides, [CLI reference](docs/cli.md), [configuration](docs/configuration.md), [known limitations](docs/known-limitations.md), [related work](docs/related-work-research.md).

## Development

```bash
uv sync --all-extras --group docs
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run pytest --cov                       # includes slow subprocess tests; coverage gate 90%
RATCHET_LIVE_TESTS=1 uv run pytest tests/live -m live    # real providers, needs keys
```

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
