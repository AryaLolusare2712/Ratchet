# Observability

## Local traces (always on)

Every run is one trace (`trace_id` = run ID), stored in the workspace database, so tracing works with no backend:

```bash
ratchet traces list
ratchet traces show RUN_ID
```

Span names and attributes follow the **OpenTelemetry GenAI semantic conventions** (status: Development; now maintained in `open-telemetry/semantic-conventions-genai`, checked 2026-12-05):

| Span | Name | Key attributes |
|---|---|---|
| run | `invoke_agent {gen_ai.agent.name}` | `gen_ai.operation.name=invoke_agent`, `gen_ai.agent.name` |
| model call | `{gen_ai.operation.name} {gen_ai.request.model}` | `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.response.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` |
| tool call | `execute_tool {gen_ai.tool.name}` | `gen_ai.tool.name`, `gen_ai.tool.call.id` |

Ratchet-specific attributes use the `ratchet.` prefix (`ratchet.effect_class`, `ratchet.idempotency_key`, `ratchet.attempt`, `ratchet.cost_usd`...). Every attribute passes through the redactor before it is stored or exported.

## Exporting to OpenTelemetry

```bash
uv pip install -e ".[otel]"
```

In `.env`:

```bash
RATCHET_OTEL_ENABLED=true
# Langfuse: these three are enough
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
```

Ratchet builds the endpoint `{LANGFUSE_HOST}/api/public/otel/v1/traces` and the Basic auth header itself. For Arize Phoenix, Jaeger or a collector, use the standard variables instead (`OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS`).

The bridge buffers a trace's spans and exports them parent-first when the run span ends, so backends receive correct parent links.

The OTel export path is covered by tests with an in-memory exporter; it has not been tested against a live Langfuse or Phoenix instance (see [known limitations](../known-limitations.md)).

## Reports

`ratchet eval`, `ratchet chaos` and `ratchet review` write self-contained reports (HTML with escaped content, no scripts and a strict Content-Security-Policy; Markdown; JSON). `ratchet report` lists and exports them.
