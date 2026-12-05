"""Tracing with OpenTelemetry GenAI semantic-convention attribute names.

Every run produces one trace (``trace_id`` = run ID). Spans are stored in the
local SQLite trace store, so tracing works with no backend at all, and can be
mirrored to any OpenTelemetry exporter (Langfuse, Arize Phoenix, Jaeger...)
with :class:`~ratchet.observe.otel.OTelBridge`.

Attribute names follow the OpenTelemetry GenAI semantic conventions (status:
Development), checked on 2026-12-05 at
https://github.com/open-telemetry/semantic-conventions-genai:

* model spans are named ``{gen_ai.operation.name} {gen_ai.request.model}``
  (``chat claude-haiku-5-5``) and carry ``gen_ai.operation.name``,
  ``gen_ai.provider.name``, ``gen_ai.request.model``, ``gen_ai.response.model``,
  ``gen_ai.usage.input_tokens`` and ``gen_ai.usage.output_tokens``;
* tool spans are named ``execute_tool {gen_ai.tool.name}`` and carry
  ``gen_ai.tool.name`` and ``gen_ai.tool.call.id``;
* the run span is ``invoke_agent {gen_ai.agent.name}``.

Ratchet-specific attributes use the ``ratchet.`` prefix.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Protocol

from ratchet._util import canonical_json, new_id, now_iso
from ratchet.observe.redact import NULL_REDACTOR, Redactor
from ratchet.storage import Database, register_schema

register_schema(
    "traces",
    """
    CREATE TABLE IF NOT EXISTS spans (
        span_id TEXT PRIMARY KEY,
        trace_id TEXT NOT NULL,
        parent_id TEXT,
        name TEXT NOT NULL,
        kind TEXT NOT NULL,
        start_ts TEXT NOT NULL,
        end_ts TEXT NOT NULL,
        status TEXT NOT NULL,
        attributes_json TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS spans_trace ON spans(trace_id, start_ts);
    """,
)


@dataclass
class Span:
    """A finished or in-progress span."""

    span_id: str
    trace_id: str
    parent_id: str | None
    name: str
    kind: str
    start_ts: str
    end_ts: str = ""
    status: str = "ok"
    attributes: dict[str, Any] = field(default_factory=dict[str, Any])

    def set(self, key: str, value: Any) -> None:
        """Set an attribute."""
        self.attributes[key] = value

    def set_many(self, values: dict[str, Any]) -> None:
        """Set several attributes."""
        self.attributes.update(values)


class SpanExporter(Protocol):
    """Receives finished spans (already redacted)."""

    def export(self, span: Span) -> None:
        """Export one span."""
        ...


class Tracer:
    """Creates spans, redacts them and stores them locally.

    Args:
        db: Database for the local trace store. ``None`` keeps spans in memory only.
        redactor: Applied to every attribute before storage or export.
        exporters: Extra destinations such as an OpenTelemetry bridge.

    """

    def __init__(self, db: Database | None = None, redactor: Redactor = NULL_REDACTOR, exporters: list[SpanExporter] | None = None) -> None:
        self.db = db
        self.redactor = redactor
        self.exporters = exporters or []
        self.memory: list[Span] = []
        self._stack: list[Span] = []

    @contextmanager
    def span(self, name: str, trace_id: str, kind: str = "internal", attributes: dict[str, Any] | None = None) -> Generator[Span]:
        """Open a span as a child of the current one; it is stored when the block exits."""
        parent = self._stack[-1].span_id if self._stack and self._stack[-1].trace_id == trace_id else None
        s = Span(new_id("span"), trace_id, parent, name, kind, now_iso(), attributes=dict(attributes or {}))
        self._stack.append(s)
        try:
            yield s
        except BaseException as exc:
            s.status = "error"
            s.set("error.type", type(exc).__name__)
            raise
        finally:
            self._stack.pop()
            s.end_ts = now_iso()
            self._finish(s)

    def event(self, name: str, trace_id: str, attributes: dict[str, Any] | None = None) -> None:
        """Record a zero-duration span for a point event (policy decision, fault, resume...)."""
        with self.span(name, trace_id, kind="event", attributes=attributes):
            pass

    def _finish(self, s: Span) -> None:
        s.attributes = self.redactor.data(s.attributes)
        s.name = self.redactor.text(s.name)
        self.memory.append(s)
        if self.db is not None:
            self.db.execute(
                "INSERT OR REPLACE INTO spans(span_id, trace_id, parent_id, name, kind, start_ts, end_ts, status, attributes_json)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (s.span_id, s.trace_id, s.parent_id, s.name, s.kind, s.start_ts, s.end_ts, s.status, canonical_json(s.attributes)),
            )
        for exp in self.exporters:
            exp.export(s)


@dataclass(frozen=True)
class TraceSummary:
    """One row of ``ratchet traces list``."""

    trace_id: str
    spans: int
    start_ts: str
    end_ts: str
    errors: int


class TraceStore:
    """Read access to the local trace store."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list(self, limit: int = 20) -> list[TraceSummary]:
        """Most recent traces first."""
        rows = self.db.query(
            "SELECT trace_id, COUNT(*) AS n, MIN(start_ts) AS s, MAX(end_ts) AS e, SUM(status='error') AS errs"
            " FROM spans GROUP BY trace_id ORDER BY s DESC LIMIT ?",
            (limit,),
        )
        return [TraceSummary(r["trace_id"], r["n"], r["s"], r["e"], r["errs"] or 0) for r in rows]

    def get(self, trace_id: str) -> list[Span]:
        """All spans of a trace in start order."""
        rows = self.db.query("SELECT * FROM spans WHERE trace_id=? ORDER BY start_ts, rowid", (trace_id,))
        return [
            Span(
                r["span_id"],
                r["trace_id"],
                r["parent_id"],
                r["name"],
                r["kind"],
                r["start_ts"],
                r["end_ts"],
                r["status"],
                json.loads(r["attributes_json"]),
            )
            for r in rows
        ]
