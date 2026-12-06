# CLI reference

Every command has `--help` with examples. Global options: `--home PATH` (workspace, default `RATCHET_HOME` or `.ratchet`), `--env-file PATH`, `--debug` (full tracebacks), `--version`. Errors print one readable message with a hint.

Most commands take `-d/--domain` (`shopdesk`, `itdesk` or `module:attribute`; env `RATCHET_DOMAIN`). Commands that call a model take `-p/--provider`, `-m/--model` and `--max-cost`.

| Command | What it does |
|---|---|
| `ratchet init [-d DOMAIN]` | Create the workspace and version 1 of the domain's harness spec. |
| `ratchet doctor` | Check Python, extras, settings (keys shown as set/unset, never printed), workspace, and run one offline task. With the `openai_compatible` provider it also reads the Ollama server's version and context length and warns below 8,192 tokens. |
| `ratchet run [TEXT] [--task ID] [--env-from ID] [--spec-version N]` | Run one task on the journaled runtime. The environment is kept under the workspace so the run can be resumed. |
| `ratchet resume RUN_ID` | Continue a run after a crash, an approval decision, a model outage or a resolved unknown effect. |
| `ratchet runs` | List recent runs. |
| `ratchet eval [-s SPLIT]... [-k N] [-t ID]... [--record] [--replay] [--spec-version N] [--seed N] [--report FILE]` | Evaluate a spec on the suite: success with 95% bootstrap CIs, pass@k, pass^k per split. `--record` saves recordings for `improve`. |
| `ratchet replay TASK_ID [--spec-version N]` | Replay one recorded task against a spec version in the sandbox. |
| `ratchet chaos [--schedule NAME|FILE] [--tasks N] [-t ID]... [--seed N] [--kill-after 6,14] [--modes ratchet,naive] [--workers N] [--report FILE]` | Run tasks in real subprocesses under faults; compare with the naive restart baseline. |
| `ratchet improve [--proposer offline|llm] [-k N] [--min-effect X]` | One improvement iteration: mine train failures, propose, lint, validate in replay. Applies nothing. |
| `ratchet review [ID] [--status S] [--report FILE]` | List proposals, or show one with all evidence. |
| `ratchet approve ID [--by NAME] [--reason TEXT] [--override-linter]` | Apply a proposal as a new spec version (human decision; re-linted). |
| `ratchet reject ID [--by NAME] [--reason TEXT]` | Reject a proposal. |
| `ratchet rollback --to N [--reason TEXT]` | Restore an earlier spec as a new version. |
| `ratchet spec show [--version N]` / `history` / `diff A B` | Inspect spec versions. |
| `ratchet approvals list` / `approve ID` / `reject ID` | Decide paused tool calls. |
| `ratchet effects list` / `resolve KEY --happened|--did-not-happen` | Inspect the effect ledger; record what really happened to an unknown effect. |
| `ratchet traces list` / `show RUN_ID` | Browse stored (redacted) traces. |
| `ratchet report [ID] [--out FILE]` | List saved reports or export one (`.html`, `.md`, `.json`). |
| `ratchet demo [all|crash|improve] [-d DOMAIN] [--iterations N]` | The offline story end to end, in its own workspace. |
