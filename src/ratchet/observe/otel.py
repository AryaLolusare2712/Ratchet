"""Optional bridge that mirrors Ratchet spans to OpenTelemetry.

Install with ``pip install "ratchet-agents[otel]"`` and set
``RATCHET_OTEL_ENABLED=true``. The standard OpenTelemetry environment variables
(``OTEL_EXPORTER_OTLP_ENDPOINT``, ``OTEL_EXPORTER_OTLP_HEADERS``...) configure
the destination. For Langfuse, setting ``LANGFUSE_PUBLIC_KEY``,
``LANGFUSE_SECRET_KEY`` and ``LANGFUSE_HOST`` is enough: the endpoint
``{host}/api/public/otel/v1/traces`` and Basic auth header are built for you.
For Arize Phoenix, point ``OTEL_EXPORTER_OTLP_ENDPOINT`` at the collector
(``http://localhost:6006`` by default). See ``docs/guides/observability.md``.
"""

from __future__ import annotations

import base64
from datetime import datetime
from typing import Any

from ratchet.config import RatchetSettings
from ratchet.errors import ProviderNotInstalledError
from ratchet.observe.tracer import Span


class OTelBridge:
    """Re-emits finished Ratchet spans through an OpenTelemetry ``TracerProvider``.

    Spans are created after the fact with their original start and end times.
    Parent/child links inside one run are preserved.
    """

    def __init__(self, tracer_provider: Any) -> None:
        self._tracer = tracer_provider.get_tracer("ratchet")
        self._provider = tracer_provider
        self._contexts: dict[str, Any] = {}

    @classmethod
    def from_settings(cls, settings: RatchetSettings) -> OTelBridge:
        """Build a bridge with an OTLP/HTTP exporter configured from settings and env vars."""
        try:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor
        except ImportError as exc:
            raise ProviderNotInstalledError(
                "OpenTelemetry packages are not installed.", hint='Install them with: uv pip install "ratchet-agents[otel]"'
            ) from exc
        kwargs: dict[str, Any] = {}
        if settings.langfuse_public_key and settings.langfuse_secret_key and settings.langfuse_host:
            raw = f"{settings.langfuse_public_key.get_secret_value()}:{settings.langfuse_secret_key.get_secret_value()}"
            kwargs["endpoint"] = settings.langfuse_host.rstrip("/") + "/api/public/otel/v1/traces"
            kwargs["headers"] = {"Authorization": "Basic " + base64.b64encode(raw.encode()).decode(), "x-langfuse-ingestion-version": "4"}
        provider = TracerProvider(resource=Resource.create({"service.name": "ratchet"}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(**kwargs)))
        return cls(provider)

    def export(self, span: Span) -> None:
        """Mirror one span."""
        from opentelemetry import trace
        from opentelemetry.trace import SpanKind, Status, StatusCode

        parent_ctx = self._contexts.get(span.parent_id or "")
        kind = SpanKind.CLIENT if span.kind == "client" else SpanKind.INTERNAL
        attrs = {k: v if isinstance(v, (str, bool, int, float)) else str(v) for k, v in span.attributes.items()}
        otel_span = self._tracer.start_span(span.name, context=parent_ctx, kind=kind, attributes=attrs, start_time=_ns(span.start_ts))
        if span.status == "error":
            otel_span.set_status(Status(StatusCode.ERROR))
        self._contexts[span.span_id] = trace.set_span_in_context(otel_span)
        otel_span.end(end_time=_ns(span.end_ts))

    def shutdown(self) -> None:
        """Flush and stop the exporter."""
        self._provider.shutdown()


def _ns(iso: str) -> int:
    return int(datetime.fromisoformat(iso).timestamp() * 1_000_000_000)
