# 0003. SQLite as the default journal

## Context

The journal must survive process kills and, for real runs, power loss. It should need no setup, work on Windows, macOS and Linux, and be inspectable.

## Decision

SQLite in WAL mode. Real runs use `synchronous=FULL` (every commit is fsynced). Evals, replays and demos, whose journals are scratch data, use `synchronous=NORMAL`, which is still safe against process crashes but may lose the last commits on power loss. The same database file holds the journal, effect ledger, approvals, traces, recordings and proposals; spec versions are plain YAML files.

## Consequences

* Zero infrastructure; `sqlite3` is in the standard library.
* One writer at a time. Fine for one machine and the parallelism used in chaos runs (separate processes, short transactions, busy timeout); not suitable for many machines sharing a journal. For that, implement `JournalStore` on a server database ([guide](../guides/storage-backend.md)).
* `synchronous=FULL` costs latency per write; that is negligible next to a model call.
