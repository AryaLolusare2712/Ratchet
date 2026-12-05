# Research notes (checked 2026-12-05)

Facts Ratchet's code relies on, where they came from, and what was *not* verified. Related academic and open-source work is in [related work](related-work-research.md).

## Model IDs and prices

Prices are USD per million tokens, standard tier, short prompts, as listed on each vendor's official page on 2026-12-05. They are in `src/ratchet/models/pricing.py`; override with `RATCHET_PRICE_OVERRIDES` when they change.

### Anthropic

Sources: `platform.claude.com/docs/en/about-claude/models/overview`, `.../model-deprecations`, `.../pricing`, `.../agents-and-tools/tool-use/overview`.

| Model ID | Input | Output | Note |
|---|---|---|---|
| `claude-fable-5-2` | 8.00 | 40.00 | |
| `claude-opus-5-5` | 4.00 | 20.00 | the overview's default recommendation |
| `claude-sonnet-5-5` | 2.00 | 10.00 | |
| `claude-haiku-5-5` | 0.10 | 0.50 | prompts up to 100k tokens; 0.50 / 2.50 above |

Ratchet's default is `claude-haiku-5-5` (cheapest current model). Tool use format confirmed on the tool-use page: tools with `name`, `description`, `input_schema`; responses with `tool_use` blocks (`id`, `name`, `input`); results returned as `tool_result` blocks with `tool_use_id`. The deprecations page says `temperature`, `top_p` and `top_k` were removed in API version 2026-10-21; Ratchet does not send them.

### OpenAI

Sources: `developers.openai.com/api/docs/models`, `.../deprecations`, `.../pricing`, `.../guides/function-calling`, `.../guides/migrate-to-responses`.

| Model ID | Input | Output | Note |
|---|---|---|---|
| `gpt-6.2-astra` | 8.00 | 40.00 | flagship |
| `gpt-6.2-sol` | 2.00 | 10.00 | |
| `gpt-6.1-terra` | 1.00 | 5.00 | |
| `gpt-6-luna` | 0.10 | 0.50 | "most efficient"; named as the replacement for most mini/nano models |
| `gpt-5.6-luna` | 0.20 | 1.20 | |

Ratchet's default is `gpt-6-luna`. The OpenAI provider uses the **Responses API**, because the function-calling guide says some current models require it for tool calling and the migration guide recommends it for new projects. The OpenAI-*compatible* provider uses Chat Completions, which is what local servers implement. Several older IDs (`gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `o3`) were listed with a shutdown date of 2026-12-11 and are deliberately not defaults.

### Google Gemini

Sources: `aistudio.google.com/docs/models`, `.../deprecations`, `.../pricing`, `.../function-calling` (the `ai.google.dev` URLs redirect there).

| Model ID | Input | Output | Note |
|---|---|---|---|
| `gemini-3.8-flash` | 0.75 | 3.75 | stable; listed to rise to 1.50 / 7.50 from 2027-01-01 |
| `gemini-3.6-flash` | 0.75 | 3.75 | stable; same scheduled rise |
| `gemini-3.5-flash-lite` | 0.30 | 2.50 | stable |

Ratchet's default is `gemini-3.5-flash-lite`. **Not verified:** the function-calling page now documents an Interactions API (`client.interactions.create`). Ratchet's Gemini provider uses `client.models.generate_content` with function declarations from the `google-genai` SDK. That call path was written against the SDK, but it is not shown on the current docs page and was not exercised against the live API (no key). It is covered only by tests with a mocked client. See [known limitations](known-limitations.md).

## Protocols and conventions

* **OpenTelemetry GenAI semantic conventions**: now maintained in `github.com/open-telemetry/semantic-conventions-genai` (the opentelemetry.io pages show a "moved" notice). Status Development. Ratchet uses `gen_ai.operation.name`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.tool.name`, `gen_ai.tool.call.id`, `gen_ai.agent.name`, and the span names `invoke_agent {agent}`, `{operation} {model}`, `execute_tool {tool}`.
* **Langfuse OTLP**: endpoint `{host}/api/public/otel/v1/traces` with HTTP Basic auth from the public and secret keys (`langfuse.com/integrations/native/opentelemetry`).
* **Arize Phoenix**: OTLP HTTP at `http://localhost:6006/v1/traces` by default (from the `arize-phoenix-otel` PyPI README; the Arize docs site returned 403).
* **MCP**: specification revision 2026-07-28; Python SDK `mcp` 2.3.0 with the high-level `mcp.Client` (stdio via `StdioServerParameters`, Streamable HTTP via URL, or an in-process server). Tool annotations are hints that clients should not trust from untrusted servers, so Ratchet ignores them unless told otherwise.
* **Idempotency keys** (Stripe's documented behaviour, `docs.stripe.com/api/idempotent_requests`): same key and same parameters return the original result; same key with different parameters is an error. The ShopDesk payment simulator follows this.
* **pass^k**: from τ-bench (Yao et al., 2024, arXiv 2406.12045). **pass@k** unbiased estimator: Chen et al., 2021 (arXiv 2107.03374).

## Library versions

`uv.lock` pins the exact versions the test suite ran with (for example `anthropic` 2.17.0, `openai` 3.65.0, `google-genai` 3.7.0, `mcp` 2.3.0, `opentelemetry-sdk` 1.46.1, `pydantic` 2.14.4). Only those versions were tested; versions between the lower bounds in `pyproject.toml` and the locked ones were not.
