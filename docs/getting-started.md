# Getting started

## Install

Ratchet needs Python 3.11 or newer. From a clone of the repository:

```bash
uv sync                       # or: python -m venv .venv && pip install -e .
uv run ratchet --version
uv run ratchet doctor         # checks settings, workspace, and runs one offline task
```

The base install has no model SDKs. Add the extras you need:

```bash
uv pip install -e ".[anthropic]"     # or openai, gemini, mcp, otel, all
```

## Offline in five minutes (no keys)

```bash
uv run ratchet demo
```

The demo has two parts and uses its own workspace (`.ratchet/demo`):

1. **crash**: refund tasks run in subprocesses that are killed right after the payment call. Ratchet resumes from its journal with no duplicate refund; the naive runtime refunds twice.
2. **improve**: record traces, mine train failures, propose spec changes, validate them in the replay sandbox, and apply the best one per iteration. In the demo the approval is automatic and labelled as such; in real use a human approves.

The same steps by hand:

```bash
uv run ratchet init                                  # workspace + spec v1 for ShopDesk
uv run ratchet run --task sd-001-simple              # one journaled run
uv run ratchet runs                                  # list runs
uv run ratchet eval --record --repeats 3             # evaluate all splits, record traces
uv run ratchet improve                               # mine, propose, lint, validate in replay
uv run ratchet review                                # list proposals
uv run ratchet review prop_...                       # full evidence for one
uv run ratchet approve prop_... --reason "matches policy"
uv run ratchet eval --split held_out                 # check transfer
uv run ratchet rollback --to 1                       # if needed; history is kept
uv run ratchet chaos --tasks 10                      # crash and fault injection vs naive restart
uv run ratchet traces list && uv run ratchet report
```

Use `-d itdesk` on any command for the second reference domain.

## With a real model

```bash
cp .env.example .env          # add ANTHROPIC_API_KEY (or OPENAI_API_KEY, GEMINI_API_KEY...)
uv pip install -e ".[anthropic]"
uv run ratchet doctor
uv run ratchet run --task sd-001-simple --provider anthropic --max-cost 0.10
uv run ratchet eval --provider anthropic --split held_out --repeats 3 --max-cost 1.00
uv run ratchet improve --provider anthropic --proposer llm --max-cost 2.00
```

Every real-model command is capped by `--max-cost` (default `RATCHET_MAX_COST_USD`, 2 USD). See [using real models](guides/real-models.md).

## Wrap your own agent

See [wrap an existing agent](guides/wrap-existing-agent.md) and `examples/wrap_existing_agent.py`.
