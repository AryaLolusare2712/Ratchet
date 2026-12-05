# 0007. A synchronous runtime

## Context

Async code is common in agent frameworks, but crash safety depends on a strict order of journal writes and side effects.

## Decision

The agent loop is synchronous. Concurrency comes from running agents in threads or processes (chaos runs use processes). The MCP client, which is async, runs on a private event loop in a background thread behind a synchronous facade.

## Consequences

* The ordering intent, then effect, then result is easy to read and to test.
* Parallel tool calls inside one step run one after another.
