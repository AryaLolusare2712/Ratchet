## What and why

## How it was tested

- [ ] `uv run ruff check . && uv run ruff format --check .`
- [ ] `uv run pyright`
- [ ] `uv run pytest --cov` (coverage gate 90%)
- [ ] Docs updated (and `uv run mkdocs build --strict` if docs changed)

## Checklist

- [ ] No test was skipped, weakened or deleted to make the suite pass
- [ ] Any new number in README/docs comes from a saved file in `benchmarks/results/`
- [ ] The improvement loop still changes only the harness spec
- [ ] No secrets in code, tests, fixtures or logs
