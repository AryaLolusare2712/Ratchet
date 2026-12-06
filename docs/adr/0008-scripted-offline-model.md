# 0008. A scripted model for offline runs, labelled everywhere

## Context

The whole system must run without API keys (tests, CI, demos, first contact), and results must be reproducible.

## Decision

`ScriptedModel` produces responses from a pure function of the request. Each bundled domain ships a script that follows the `[rule:...]` lines present in the system prompt and otherwise makes the baseline's realistic mistakes, so spec changes change its behaviour. Every report and benchmark file produced with it carries the label "scripted model, demonstrates mechanics only", and the README and docs name the scripted model wherever its numbers appear.

## Consequences

* Crash recovery, replay, linting and gating can be tested end to end, deterministically, in CI.
* Offline improvement numbers say nothing about real models; the offline proposer's targeted fixes come from the suite author's remediation hints. This is stated wherever such numbers appear.
