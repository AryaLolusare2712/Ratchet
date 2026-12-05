# 0002. Event-sourced journal; resume re-executes the loop

## Context

Options for crash safety: (a) checkpoint agent state periodically (LangGraph-style checkpointers), (b) run on a durable-execution engine (Temporal, DBOS, Restate), (c) journal each step and re-execute deterministically on resume.

## Decision

(c). Each model call and tool call is journaled as an *intent* before and a *result* after. Resume runs the loop from the start; steps with a result are answered from the journal. Model requests are fingerprinted so a resume that would take a different path fails loudly (`NonDeterminismError`). Context compaction is mechanical (no model), so it is deterministic too.

## Consequences

* No infrastructure: a single SQLite file is enough, and a `JournalStore` protocol allows other backends.
* Steps between "intent" and "result" are the only uncertain window, and the effect ledger handles exactly that window ([0004](0004-effect-classes-and-escalation.md)).
* Ratchet borrows the idea from durable-execution engines but is not one: it has no scheduler, timers or distributed workers. Users who already run Temporal or DBOS can keep them for orchestration.
* The agent loop must be deterministic given the journal; code changes between crash and resume are detected, not tolerated.
