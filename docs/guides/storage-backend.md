# Storage backends

The default backend is SQLite (`SQLiteJournal`): zero infrastructure, one file, WAL mode, `synchronous=FULL` for real runs ([ADR 0003](../adr/0003-sqlite-journal.md)). It is the right choice for one machine. For several machines writing to the same journal, implement the `JournalStore` protocol on a shared database such as Postgres.

## The protocol

`ratchet.journal.JournalStore` (see `src/ratchet/journal/store.py` for full docstrings):

| Group | Methods |
|---|---|
| Runs | `create_run`, `get_run`, `list_runs`, `set_status` |
| Events | `append`, `get_event`, `events` |
| Tool steps | `record_tool_intent(run_id, step, payload, effect)`, `record_tool_result(...)` |
| Effect ledger | `set_effect_status`, `get_effect`, `resolve_effect`, `effects` |
| Approvals | `request_approval`, `get_approval_for_step`, `decide_approval`, `list_approvals` |

## Requirements a backend must meet

1. **Durability before return.** When `append`, `record_tool_intent` or `record_tool_result` returns, the write must survive a crash of this process (and ideally of the machine). Resume correctness depends on it.
2. **Atomic tool intent.** `record_tool_intent` writes the intent event and the pending effect-ledger entry in **one transaction**; likewise `record_tool_result` writes the result and the effect status together.
3. **Write-once steps.** `model_intent`, `model_result`, `tool_intent`, `tool_result` and `policy` events are unique per (run, step, kind); a second write is ignored, not duplicated (SQLite uses a partial unique index and `INSERT OR IGNORE`; in Postgres use `ON CONFLICT DO NOTHING`).
4. **Unique idempotency keys** in the effect ledger.
5. **Ordered reads.** `events(run_id)` returns events in insertion order.

The test module `tests/unit/test_journal.py` exercises these properties against `SQLiteJournal`; run the same tests against your backend.

## Other stores

Traces, recordings and proposals use the shared `ratchet.storage.Database` wrapper (SQLite). Spec versions are plain files under `specs/`. Only the journal is behind a protocol today; see [known limitations](../known-limitations.md).
