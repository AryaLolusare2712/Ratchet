# 0005. Replay from recordings with a simulator fallback

## Context

Candidate harness changes must be evaluated many times without real side effects. Pure record/replay breaks as soon as the candidate takes a different path; a pure simulator drifts from reality.

## Decision

Replay answers a tool call from the recording when the call matches (tool plus redacted, normalised arguments; each recorded call used once, in order); otherwise from the domain's simulator if it has one; otherwise the attempt stops as **diverged** and is reported separately, never as a pass. While replay is active, real tool handlers refuse to run (`ReplaySafetyError`).

## Consequences

* Improvements that change the path can still be scored when a simulator exists.
* Divergence is visible in every comparison and a candidate that diverges more than the current spec is rejected.
* Scores in replay are only as faithful as the recordings and the simulator; final confirmation should be a live eval on held-out tasks.
