# 0004. Effect classes, idempotency keys, escalation instead of guessing

## Context

After a crash between "call the payment API" and "record the result", nobody knows whether the refund happened. Retrying may pay twice; skipping may never pay.

## Decision

* Every tool declares an effect class: `read`, `idempotent_write` or `irreversible` (the default when unspecified, including for MCP tools unless their annotations are explicitly trusted).
* Every side-effecting call gets a deterministic idempotency key (hash of run, step, tool and normalised arguments), written to an effect ledger in the same transaction as the intent, and passed to the tool.
* On resume: reads re-run; idempotent writes re-run with the same key; irreversible calls are checked with the tool's **status check** (lookup by key) when it has one; otherwise the effect is marked `unknown` and the run **escalates** to a human, who records what happened (`ratchet effects resolve`) and resumes.

## Consequences

* With honest effect classes and keys passed to systems that support them, a crash cannot cause a duplicate irreversible effect. The chaos benchmark measures this from the external systems' own effect logs.
* Tools without status checks on non-idempotent systems produce human escalations after crashes. That is a deliberate cost: guessing wrong about money or messages is worse than asking.
* Correctness depends on effect classes being declared honestly; Ratchet cannot verify them.
