# Contributing to Ratchet

Thanks for helping. Ratchet is about agents that take real actions, so correctness and honesty come before features.

## Set up

```bash
git clone https://github.com/<your-username>/Ratchet.git && cd Ratchet   # your fork of manobhisriram/Ratchet
uv sync --all-extras --group docs     # Python 3.11+
uv run pre-commit install
```

## Before you open a pull request

```bash
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run pytest --cov --cov-report=term-missing          # coverage gate: 90% on src/ratchet
uv run mkdocs build --strict                            # if you touched docs
```

* Add tests for every behaviour change. Bugs get a regression test that fails before the fix.
* **Never skip, weaken or delete a failing test to make the suite pass.** If a test must be marked expected-to-fail, write down exactly why in the test and in `docs/known-limitations.md`.
* Keep the improvement loop's boundary: it may only change the declarative `HarnessSpec`. A change that lets it touch code will not be merged.
* Safety checks (policy engine, linter, replay guard, redaction) need a test for the case they block, not only the case they allow.
* Never commit secrets. `.env` is git-ignored; use `.env.example` for documentation.

## Benchmarks and numbers

Every number in the README or docs must come from a run that was actually executed and saved under `benchmarks/results/` (JSON with command, commit and settings, plus Markdown). Scripted-model result files keep the label "scripted model, demonstrates mechanics only", and any README or docs text that quotes them names the scripted model. Do not hand-edit result files.

## Commit messages

Short imperative subject (`Add status check to ITDesk password reset`), a body explaining *why* when it is not obvious.

## Reporting bugs and proposing features

Use the issue templates at https://github.com/manobhisriram/Ratchet/issues; questions and ideas are welcome in [Discussions](https://github.com/manobhisriram/Ratchet/discussions). For security problems, follow [SECURITY.md](SECURITY.md) instead of opening an issue.

By contributing you agree that your contributions are licensed under the Apache License 2.0 and that you follow the [Code of Conduct](CODE_OF_CONDUCT.md).
