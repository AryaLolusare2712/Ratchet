# Evals

## Task suites

A suite is YAML data: tasks with an input message, a `seed` (the environment state to set up), a split, how a simulated human answers approval requests, and graders. See [writing a task suite](../guides/task-suite.md).

**Splits.**

| Split | Used for |
|---|---|
| `train` | Failures are mined from here, and only from here. |
| `validation` | The accept rule for proposals is decided here. |
| `held_out` | Reported only. Never mined, never shown to a proposer, never used to accept or reject anything. |

Bundled suites: ShopDesk has 66 tasks (27 train / 20 validation / 19 held-out), ITDesk 29 (10 / 10 / 9).

## Graders

All graders of a task must pass for the task to pass.

* **state**: a deterministic check of the final environment snapshot, by dot path (`refund_totals.O1023 equals 120.0`, `lte`, `gte`, `one_of`). This is the main grader, as in tau-bench: it checks what actually happened, not what the agent said.
* **trajectory**: rules over the tool sequence: `called`, `not_called`, `called_before`, `max_calls`, `no_policy_denials`.
* **outcome**: the run's final status (`completed`, `escalated`, `awaiting_approval`...).
* **llm_judge**: a rubric checked by a real model. Skipped (and reported as skipped) offline. Write rubrics as concrete pass/fail criteria ("the email states the refunded amount and does not promise a replacement"), not as quality scores.

Each grader has a `category` (the failure mechanism it detects, used for clustering) and optionally a `remediation` used only by the offline proposer (see [improvement loop](improvement-loop.md)).

## Metrics

For each split, with `k` attempts per task:

* **success**: mean per-task pass rate, with a **95% percentile bootstrap interval over tasks**. Tasks are the sampling unit; repeated attempts of one task are not independent.
* **pass@k**: chance that at least one of k attempts passes (unbiased estimator `1 - C(n-c,k)/C(n,k)`, Chen et al. 2021).
* **pass^k**: chance that *all* k attempts pass (`C(c,k)/C(n,k)`, Yao et al. 2024, tau-bench). For agents that act on real systems this is the number that matters.
* tokens, cost, steps, escalation rate, policy denials, and (in replay) diverged and simulated counts.

Comparisons between two spec versions use a **paired bootstrap** of the per-task difference (same tasks, same seeds).

```bash
ratchet eval -d itdesk --repeats 5 --report itdesk.html
ratchet eval --split held_out --provider anthropic --max-cost 1.00
```

Small suites give wide intervals: with 19 held-out tasks a 10-point change is often not distinguishable from noise. The reports print the intervals so nobody has to guess.
