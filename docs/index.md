# Ratchet

**A crash-safe runtime for tool-using AI agents that improves its own harness from failures, safely.**

Agents that take real actions (refunds, password resets, emails) fail in two ways that prompt engineering does not fix:

* **Infrastructure faults.** The process dies, the model API returns 429 or 500, a tool times out. A naive loop restarts and refunds the customer twice.
* **Harness faults.** The instructions miss a policy edge case, a tool description is ambiguous, the policy is too loose. The same mistake repeats until someone notices.

Ratchet handles the first with a **durable journal and an effect ledger** (every model and tool call is journaled before and after it runs; side effects get deterministic idempotency keys; a resumed run never repeats work), and the second with an **improvement loop** that only moves forward. It mines failures, proposes changes to a declarative spec, lints them for safety, validates them in a record/replay sandbox with confidence intervals, and applies them only when a human approves. Hence the name.

## Where to go next

* [Getting started](getting-started.md): install, run the offline demo, then use a real model.
* Concepts: [journal and effects](concepts/journal-and-effects.md), [tools and effect classes](concepts/tools-and-effects.md), [harness spec](concepts/harness-spec.md), [policy and the linter](concepts/policy.md), [evals](concepts/evals.md), [replay sandbox](concepts/replay.md), [improvement loop](concepts/improvement-loop.md), [chaos testing](concepts/chaos.md).
* Guides: [wrap an existing agent](guides/wrap-existing-agent.md), [use real models](guides/real-models.md), [local models with Ollama](guides/local-models-ollama.md), [write a task suite](guides/task-suite.md), [add a domain](guides/new-domain.md), [observability](guides/observability.md), [storage backends](guides/storage-backend.md).
* Reference: [CLI](cli.md), [Python API](api.md), [configuration](configuration.md).
* [Benchmarks](benchmarks.md), [known limitations](known-limitations.md), [research notes](research-notes.md), [related work](related-work-research.md), [architecture decisions](adr/index.md).

!!! note "Offline runs"
    Everything that runs without API keys uses the **scripted model**: a deterministic function that follows the rules present in the prompt. It makes crash recovery and the improvement loop's gates reproducible; it does not measure real model performance. For free real-model runs on your own machine, see [Local models with Ollama](guides/local-models-ollama.md).
