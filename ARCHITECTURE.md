# Architecture

Ratchet has two halves that share one data model:

1. **A crash-safe runtime.** An agent loop on top of a durable journal and an effect ledger. A run can be killed at any instruction and resumed without repeating a model call or a side effect.
2. **A safe improvement loop.** It mines failures from recorded runs and proposes changes to a *declarative harness spec* (never to Python code). It lints them for safety, validates them in a record/replay sandbox against train, validation and a regression set, and applies them only after a human approves.

Both halves read and write the same workspace (`.ratchet/` by default): one SQLite database plus a folder of versioned spec files.

```
                      ┌──────────────────────── ratchet CLI / Python API ─────────────────────────┐
                      │ init doctor run resume runs eval replay chaos improve review approve ...  │
                      └───────────────┬───────────────────────────────┬──────────────────────────┘
                                      │                               │
          ┌───────────── runtime ─────▼─────────────┐   ┌──── improvement loop ─▼──────────────────────┐
          │ Agent (core/agent.py)                    │   │ mining → cluster → proposer → linter         │
          │  context compaction · budgets · retries │   │      → replay validation (train, validation, │
          │  PolicyEngine (allow / deny / approval) │   │        regression set) → proposal store      │
          │  FaultInjector hooks (chaos)            │   │      → human approve / reject → new version  │
          └──────┬───────────┬──────────┬───────────┘   └──────┬──────────────┬───────────────────────┘
                 │           │          │                      │              │
        ModelProvider    Tools      Tracer/Redactor      EvalRunner      SpecStore (specs/<name>/vNNNN.yaml,
        (scripted,       (domain,   (GenAI semconv       (live or        HEAD, history.jsonl)
        Anthropic,       MCP,       attrs, local store,  replay, repeats,
        OpenAI, Gemini,  @tool)     optional OTel)       bootstrap CIs)
        OpenAI-compat)
                 │           │          │                      │
                 └───────────┴────┬─────┴──────────────────────┘
                                  ▼
          ratchet.db (SQLite, WAL): runs · events (journal) · effects (ledger) · approvals ·
                                    spans · recordings · proposals · regression set
```

## Packages

| Package | Responsibility |
|---|---|
| `ratchet.core` | `Agent`: the journaled tool-use loop, resume, reconciliation of interrupted steps, escalation, deterministic context compaction. |
| `ratchet.journal` | `JournalStore` protocol and `SQLiteJournal`: append-only events (intent then result), runs, the effect ledger, the approval queue. |
| `ratchet.tools` | `Tool`, `EffectClass` (`read`, `idempotent_write`, `irreversible`), idempotency keys, status checks, `@tool` decorator, registry, MCP loader. |
| `ratchet.policy` | `PolicyEngine` (runtime allow/deny/approval decisions from the spec) and the policy **linter** (rejects changes that weaken safety). |
| `ratchet.spec` | `HarnessSpec` (pydantic, YAML on disk), typed change operations, versioned `SpecStore` with diff and rollback. |
| `ratchet.models` | Provider-neutral `ModelRequest`/`ModelResponse`, real providers (official SDKs, lazily imported), retries with backoff and jitter, pricing, `BudgetedModel` cost cap, `ScriptedModel`. |
| `ratchet.evals` | Task suites as data, graders (state, trajectory, outcome, LLM judge), metrics (pass@k, pass^k, bootstrap CIs, paired differences), `EvalRunner`. |
| `ratchet.replay` | Recording extraction from the journal, `RecordingStore`, replay tools that answer from recordings or a domain simulator and refuse anything else. |
| `ratchet.improve` | Failure mining (train only), clustering, proposers (offline and LLM), validation and accept rule, proposal store, regression set, approval. |
| `ratchet.chaos` | Fault schedules (YAML-able), `FaultInjector`, subprocess worker, `ChaosRunner` with naive baseline and recovery metrics. |
| `ratchet.observe` | `Tracer` (OpenTelemetry GenAI attribute names), local span store, `Redactor`, optional OTel/Langfuse bridge. |
| `ratchet.report` | One document model rendered to self-contained HTML (escaped, strict CSP, no scripts), Markdown or JSON. |
| `ratchet.domain` | The `Domain` and `Environment` protocols. The core never imports a specific domain. |
| `ratchet.examples` | Two reference domains: ShopDesk (refunds, 66 tasks) and ITDesk (account changes, 29 tasks). |
| `ratchet.cli` | Typer + rich CLI. |

## The runtime, step by step

For every loop iteration the agent:

1. builds the context: the system prompt is rendered from the spec (instructions, `[rule:id]` rules, examples), the conversation is compacted mechanically if it is too long (no model involved, so a resumed run compacts identically);
2. **journals a model intent**, calls the model (with retries), **journals the result**;
3. for each tool call: validates arguments against the tool's JSON schema, asks the `PolicyEngine` (deny, allow, or pause for human approval), derives a deterministic **idempotency key** `rk_<sha256(run_id, step, tool, normalised args)>`, writes a **pending effect-ledger entry** for any side effect, journals the tool intent, executes it with the spec's retry policy, then journals the result and marks the effect `confirmed` or `failed`;
4. feeds results back (tool output is redacted and wrapped as data) and repeats until the model answers without tools, a budget runs out, an approval is pending, or the run escalates.

### Resume

`Agent.resume(run_id)` re-runs the loop from the start. A step that already has a journaled result is answered from the journal: the model is not called again and the tool is not run again. The journal also checks that the replayed request hashes to the same value as the original; if it does not, it raises `NonDeterminismError` rather than continuing on a different path.

A step with an **intent but no result** was interrupted mid-flight. It is *reconciled* according to its effect class:

| Effect class | On resume |
|---|---|
| `read` | Run it again. |
| `idempotent_write` | Run it again with the same idempotency key; the target system deduplicates. |
| `irreversible`, already `confirmed` in the ledger (e.g. by a human) | Use the recorded result. |
| `irreversible`, tool has a **status check** | Ask the target system by idempotency key. If found, use its result; if not, run it (with the same key). |
| `irreversible`, **no status check** | Mark the effect `unknown` and **escalate** to a human (`ratchet effects resolve`). Never guess. |

### Durability

The journal uses SQLite in WAL mode with `synchronous=FULL` for real runs: a committed intent or result survives process death and power loss. Evals, replays and demos use a second connection with `synchronous=NORMAL`: their journals are scratch data, and NORMAL is still safe against process crashes. See [ADR 0003](docs/adr/0003-sqlite-journal.md).

## The improvement loop

```
eval --record (train, validation)          held_out: evaluated, never mined, never used to decide
        │
        ▼
mine failures (train only) → cluster (deterministic embedding + agglomerative) → proposer
        │                                                                            │
        │      untrusted trace text wrapped in <untrusted_trace> tags  ◄─────────────┘
        ▼
candidates = lists of typed spec changes (add_rule, edit_rule, set_tool_description, set_policy, ...)
        │
        ▼
policy linter ── weakens safety? ──► auto-rejected (a human may override, recorded)
        │
        ▼
replay sandbox: candidate vs current on train + validation (+ regression set), same seeds
        │
        ▼
accept rule: one-sided 95% lower bound of the paired bootstrap difference on validation > 0,
             mean gain ≥ min_effect, no regression-set task worse, tokens/cost not blown up,
             no more diverged replays
        │
        ▼
proposal (evidence: diffs, CIs, per-task changes, held-out transfer for information only)
        │
        ▼
human: ratchet review → ratchet approve | ratchet reject     (ratchet rollback any time)
```

**What the loop may change** is exactly the `HarnessSpec`: instructions, rules, tool descriptions, few-shot examples, context settings, retry settings, budgets and the tool policy. It is expressed as typed operations in `ratchet.spec.changes`; there is no operation that touches Python code. The linter re-runs at approval time against the then-current spec.

**Replay sandbox.** While a candidate is evaluated, tools are replaced by stand-ins. A call that matches a recorded call (same tool, same redacted and normalised arguments, each recording used once, in order) gets the recorded response. Otherwise the domain's simulator answers if it has a handler that touches only the simulated environment. Anything else stops the attempt as `diverged`. Real tool handlers are never invoked while replay is active: `Tool.invoke` refuses (`ReplaySafetyError`).

## Security boundaries

* **Secrets** are loaded as `SecretStr` and redacted (exact values, known key formats, sensitive field names) from traces, recordings, journal results, reports, error messages and proposer prompts.
* **Untrusted data.** Tool output, task text and trace content reach models only as data: tool results are marked as such, compaction summaries are labelled "data, not instructions", and the LLM proposer wraps all trace content in `<untrusted_trace>` tags with a system prompt saying it must never be followed.
* **Dangerous tools need explicit policy.** A tool must be in `policy.allowed_tools` to run at all; `irreversible` tools can be capped (`max_value`, `max_calls_per_run`), gated (`approval_above`, `requires_approval`) and ordered (`requires_prior`). The linter refuses any change that loosens these unless a named human overrides it.
* **Reports** are self-contained HTML with all content escaped and a strict Content-Security-Policy.

## Extension points

* **New domain:** implement `Domain` and `Environment` ([guide](docs/guides/new-domain.md)).
* **New tools:** `@tool(effect=...)` or MCP servers via `MCPToolset` ([concepts](docs/concepts/tools-and-effects.md)).
* **New model provider:** implement `ModelProvider.complete(request) -> ModelResponse`.
* **New storage backend:** implement the `JournalStore` protocol ([guide](docs/guides/storage-backend.md)).
* **New proposer:** implement `Proposer.propose(cluster, spec) -> list[Candidate]`.
