# Architecture decision records

Short records of decisions that shape Ratchet, in the format *context, decision, consequences*. Status of all records: accepted (2026-12-05).

| # | Decision |
|---|---|
| [0001](0001-declarative-harness-spec.md) | The improvement loop changes only a declarative harness spec, never code |
| [0002](0002-event-sourced-journal.md) | Event-sourced journal with intent/result pairs; resume re-executes the loop |
| [0003](0003-sqlite-journal.md) | SQLite (WAL, `synchronous=FULL`) as the default journal |
| [0004](0004-effect-classes-and-escalation.md) | Effect classes, deterministic idempotency keys, escalate instead of guessing |
| [0005](0005-replay-sandbox.md) | Replay from recordings with a simulator fallback; divergence is a result |
| [0006](0006-accept-rule.md) | Accept rule: paired bootstrap on validation, regression set, human approval |
| [0007](0007-synchronous-runtime.md) | A synchronous runtime |
| [0008](0008-scripted-offline-model.md) | A scripted model for offline runs, labelled everywhere |
