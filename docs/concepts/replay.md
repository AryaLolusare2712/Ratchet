# The record/replay sandbox

Candidate harness changes are evaluated **without touching real systems**.

## Record

Every live run is journaled, so recording is just extraction: `ratchet eval --record` saves, per task, the tool calls and responses of a live run (redacted) as a `Recording`.

## Replay

During replay the agent's tools are replaced by sandboxed stand-ins. When the candidate agent calls a tool:

1. if the same call (tool name plus redacted, normalised arguments) is in the recording, the recorded response is returned. Each recorded call is used at most once, in order;
2. otherwise, if the domain has a **simulator** handler for that tool, it answers from a simulated environment (counted as `simulated`);
3. otherwise the attempt stops as **diverged**. Diverged attempts are reported separately and never count as passes.

Side-effecting calls answered from the recording are also applied to the simulated environment, so final-state graders see a consistent state.

```bash
ratchet eval --record --task sd-001-simple
ratchet replay sd-001-simple --spec-version 2
ratchet eval --replay --spec-version 2
```

## Safety

While replay is active a context flag is set, and `Tool.invoke` raises `ReplaySafetyError` for any real tool. Stand-ins are separate objects that hold no reference to real handlers or to the live environment. Both properties are covered by tests (`tests/unit/test_replay.py`).

## Why both recordings and a simulator

A better harness often takes a *different* path (it looks up the policy before refunding, or refunds a smaller amount). Pure recordings would mark every such run as diverged, so improvements could never be measured. The simulator lets the candidate explore while staying inside a fake world; recordings keep the replay faithful where the paths agree. A domain without a simulator still works; changes that alter the path are then reported as diverged instead of being scored.
