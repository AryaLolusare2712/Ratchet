# Chaos benchmark: Ratchet vs naive restart

> **Scripted model, demonstrates mechanics only. These numbers are not a measurement of any real model.**

Command: `python benchmarks/chaos_benchmark.py`  
Commit: `7f2d7de`, Ratchet 0.1.0, Python 3.11.15, Windows-10-10.0.19045-SP0  
Started: 2026-12-05T12:16:58+00:00. 16 tasks per configuration, seeds [0, 1, 2]. Every task runs in real subprocesses.

Tasks are sampled (deterministically per seed) from those that pass a fault-free run and perform at least one irreversible action, so every task can show a duplicate side effect or a failed recovery.

* **recovered**: disrupted task runs whose fault-free reference passes and that still pass the task's graders; Wilson 95% interval.
* **passed or handed to a human**: passed, or stopped and escalated because an irreversible call without a status check was cut off mid-call (Ratchet will not guess whether it happened). A person resolves it with `ratchet effects resolve` and resumes.
* **duplicate irreversible effects**: the same logical irreversible effect executed more than once in the external system (counted from the system's own effect log).
* **extra tokens / time**: compared with the same mode's fault-free reference run of the same tasks. Negative values mean runs stopped early (escalations).

## shopdesk: crash after every irreversible call (each once)

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 48 | 100.0% | 100.0% | 100.0% | 100.0% of 48 [92.6%, 100.0%] | 0 | 74 | 0 | 74 / 0 / 0 | +0% | +45% |
| naive | 48 | 100.0% | 0.0% | 0.0% | 0.0% of 48 [0.0%, 7.4%] | 48 | 122 | 0 | 74 / 0 / 0 | +73% | +76% |

## shopdesk: mixed: crashes, timeouts, 429, 5xx, truncated output, model errors, slowness

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 48 | 100.0% | 100.0% | 100.0% | 100.0% of 48 [92.6%, 100.0%] | 0 | 74 | 0 | 80 / 0 / 14 | +0% | +64% |
| naive | 48 | 100.0% | 10.4% | 10.4% | 10.4% of 48 [4.5%, 22.2%] | 71 | 145 | 0 | 80 / 0 / 14 | +90% | +103% |

## shopdesk: external kill after 4, 9 and 14 journal events

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 48 | 100.0% | 100.0% | 100.0% | 100.0% of 48 [92.6%, 100.0%] | 0 | 74 | 0 | 0 / 144 / 0 | +0% | +51% |
| naive | 48 | 100.0% | 18.8% | 18.8% | 18.8% of 48 [10.2%, 31.9%] | 39 | 113 | 0 | 0 / 144 / 0 | +128% | +111% |

## itdesk: crash after every irreversible call (each once)

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 18 | 100.0% | 0.0% | 100.0% | 0.0% of 18 [0.0%, 17.6%] | 0 | 18 | 18 | 18 / 0 / 0 | -45% | +9% |
| naive | 18 | 100.0% | 0.0% | 0.0% | 0.0% of 18 [0.0%, 17.6%] | 18 | 45 | 0 | 27 / 0 / 0 | +62% | +70% |

## itdesk: mixed: crashes, timeouts, 429, 5xx, truncated output, model errors, slowness

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 18 | 100.0% | 27.8% | 100.0% | 27.8% of 18 [12.5%, 50.9%] | 0 | 18 | 13 | 23 / 0 / 5 | -32% | +32% |
| naive | 18 | 100.0% | 11.1% | 11.1% | 11.1% of 18 [3.1%, 32.8%] | 22 | 46 | 0 | 26 / 0 / 10 | +81% | +82% |

## itdesk: external kill after 4, 9 and 14 journal events

| mode | task runs | completed | succeeded | passed or handed to a human | recovered (95% CI) | duplicate irreversible effects | irreversible effects executed | unknown effects escalated | crashes / kills / outages | extra tokens | extra time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ratchet | 18 | 100.0% | 100.0% | 100.0% | 100.0% of 18 [82.4%, 100.0%] | 0 | 18 | 0 | 0 / 54 / 0 | +0% | +51% |
| naive | 18 | 100.0% | 0.0% | 0.0% | 0.0% of 18 [0.0%, 17.6%] | 9 | 36 | 0 | 0 / 54 / 0 | +111% | +112% |

Total wall time: 2608s. Raw per-task results: `chaos.json`.
