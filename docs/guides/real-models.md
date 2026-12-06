# Using real models

## Providers

| Provider | Extra | Key | Default model | API used |
|---|---|---|---|---|
| `anthropic` | `ratchet-agents[anthropic]` | `ANTHROPIC_API_KEY` | `claude-haiku-5-5` | Messages API, tool use |
| `openai` | `ratchet-agents[openai]` | `OPENAI_API_KEY` | `gpt-6-luna` | Responses API, function calling |
| `gemini` | `ratchet-agents[gemini]` | `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | `gemini-3.5-flash-lite` | `google-genai` `models.generate_content`, automatic function calling off |
| `openai_compatible` | `ratchet-agents[openai]` | `OPENAI_COMPAT_API_KEY` (optional) | set `RATCHET_OPENAI_COMPAT_MODEL` | Chat Completions at `OPENAI_COMPAT_BASE_URL` (Ollama, vLLM, LM Studio...) |

For free local models, see [Local models with Ollama](local-models-ollama.md).

Defaults are the cheapest current model of each vendor as of 2026-12-05 (see [research notes](../research-notes.md)). Override with `RATCHET_<VENDOR>_MODEL`, `RATCHET_MODEL` or `--model`.

## Cost control

* Every real-model command has `--max-cost` (default `RATCHET_MAX_COST_USD`, 2.00 USD). The model is wrapped in a `BudgetedModel` that refuses the next call once the cap is reached (`CostCapExceededError`); the run stops cleanly and can be resumed later.
* The spec's `budgets.max_cost_usd` caps a single run.
* Prices come from `src/ratchet/models/pricing.py` (checked 2026-12-05). Unknown models are counted as $0 and flagged; set `RATCHET_PRICE_OVERRIDES='{"my-model": [0.5, 1.5]}'` for those.
* `benchmarks/model_comparison.py --dry-run` prints the estimated cost of a comparison before you spend anything.

## Retries and timeouts

Each call has a timeout (`RATCHET_TIMEOUT_S`) and up to `RATCHET_MAX_RETRIES` attempts with exponential backoff, full jitter and `Retry-After` support. 429 and 5xx responses and timeouts are retried; other errors are not. SDK-level automatic retries are switched off so one policy is in charge.

## Running

```bash
cp .env.example .env               # add a key
uv pip install -e ".[anthropic]"
uv run ratchet doctor
uv run ratchet run --task sd-001-simple --provider anthropic --max-cost 0.10
uv run ratchet eval --provider anthropic --split held_out --repeats 3 --max-cost 1.00
uv run ratchet eval --provider anthropic --record --repeats 1 --max-cost 1.00
uv run ratchet improve --provider anthropic --proposer llm --max-cost 2.00
uv run python benchmarks/model_comparison.py --dry-run
uv run python benchmarks/model_comparison.py --domain itdesk --split held_out --repeats 3 --max-cost 2
```

## Live tests

`tests/live` calls real providers with a few short requests (well under a cent each at the listed prices). They are skipped unless you opt in:

```bash
RATCHET_LIVE_TESTS=1 uv run pytest tests/live -m live
```

They run with your own keys; the release gate runs the rest of the suite. See [known limitations](../known-limitations.md).
