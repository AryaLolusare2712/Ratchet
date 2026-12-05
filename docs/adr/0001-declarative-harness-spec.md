# 0001. The improvement loop changes only a declarative harness spec

## Context

Automated harness search can edit code (Meta-Harness searches over harness code; NeoSigma's auto-harness lets a coding agent edit `agent.py`). Code edits are expressive but hard to review, hard to lint for safety, and can change behaviour anywhere, including the safety machinery itself.

## Decision

Everything tunable lives in a `HarnessSpec` (YAML, pydantic with `extra="forbid"`): instructions, rules, tool descriptions, examples, context, retry, budgets and tool policy. Proposals are lists of typed operations from `ratchet.spec.changes`. No operation can reference Python code, tool handlers, graders or the suite.

## Consequences

* Every proposal is a small, readable YAML diff that a human can review in a minute, and that the linter can compare structurally.
* Some improvements are out of reach (a new tool, a different retrieval strategy). Those remain human engineering work.
* Rollback is trivial: a spec version is a file.
