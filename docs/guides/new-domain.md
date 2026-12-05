# Adding a domain

A domain bundles what Ratchet needs to evaluate, stress and improve an agent for one business area. Ratchet's core never imports a specific domain: domains are loaded by import path (`--domain mypkg.billing:domain`). ITDesk (`src/ratchet/examples/itdesk/`) was added this way with no change to the core, and is the best template to copy.

## The protocols

```python
class Environment(Protocol):
    def snapshot(self) -> dict[str, Any]: ...        # state graders look at (plain JSON-like data)
    def effect_log(self) -> list[dict[str, Any]]: ... # every external side effect actually executed,
                                                     # each with "tool" and "logical_key"
    def close(self) -> None: ...

class Domain(Protocol):
    name: str
    def create_environment(self, task: Task, path: Path | None = None) -> Environment: ...
    def open_environment(self, path: Path) -> Environment: ...       # re-open after a crash
    def tools(self) -> list[Tool]: ...                              # handlers act on ctx.env
    def simulator(self) -> dict[str, SimulatorHandler]: ...         # replay stand-ins, or {}
    def default_spec(self) -> HarnessSpec: ...
    def suite(self) -> TaskSuite: ...
    def scripted_policy(self) -> Script | None: ...                 # offline script, or None
```

## Steps

1. **Environment.** Keep its state somewhere that survives a process kill (the bundled domains use one SQLite file per task), so chaos runs and resumes see the real state. Make external services behave like the real ones, including their idempotency support or lack of it, and record every executed side effect in `effect_log()` with a `logical_key` that identifies "the same effect" (for a refund: order and amount). Duplicate counting in chaos runs relies on it.
2. **Tools.** Give each an honest effect class and pass `ctx.idempotency_key` to services that accept one. Add a `status_check` for irreversible tools whose service can answer "did this happen?".
3. **Simulator** (optional but recommended). Handlers that only touch `ctx.env` (a simulated environment) let the replay sandbox score candidates that take a different path from the recording. Without it such candidates are reported as diverged.
4. **Baseline spec.** A YAML spec with the job description, the safety rules you will never give up (`safety: true`), and the tool policy.
5. **Task suite.** See [writing a task suite](task-suite.md).
6. **Scripted policy** (optional). A deterministic function of the request that lets the domain run offline in tests and demos. It must only react to what is in the prompt, so spec changes change its behaviour. Label every result from it as scripted.
7. **Expose it**: `domain = MyDomain()` at module level, then `ratchet init -d mypkg.mydomain:domain`.

`load_domain` checks the object against the protocol and gives a clear error if something is missing. `tests/unit/test_reports_tools.py` shows the kind of contract tests worth copying.
