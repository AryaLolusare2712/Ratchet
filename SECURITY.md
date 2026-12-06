# Security policy

## Supported versions

Only the latest release receives security fixes while the project is in alpha (0.x).

## Reporting a vulnerability

Please **do not open a public issue**. Use GitHub's private vulnerability reporting: [report a vulnerability](https://github.com/manobhisriram/Ratchet/security/advisories/new) (also under the repository's Security tab). Include what you found, how to reproduce it, and the impact you expect. We aim to acknowledge reports within 5 working days and to agree on a disclosure date with you.

## What counts

Ratchet is a safety layer for agents that act on real systems, so we are especially interested in:

* ways to make a resumed or retried run **repeat an irreversible effect**;
* ways for the improvement loop to **change anything other than the harness spec**, or to get a safety-weakening change past the linter without the recorded override;
* ways for real tools to run **inside the replay sandbox**;
* **secrets** appearing in traces, reports, recordings, journal results, error messages or proposer prompts;
* trace, tool or task content being treated as **instructions** in a way that bypasses runtime policy;
* script execution or data exfiltration through generated **HTML reports**.

Known, documented limits (for example the linter's text heuristic) are listed in [docs/known-limitations.md](docs/known-limitations.md); reports that show a practical exploit of them are still welcome.

## Handling secrets

API keys are read from the environment or `.env` (git-ignored) as `SecretStr` and are never printed. If you believe a key was exposed by Ratchet, rotate it with the provider first, then report.
