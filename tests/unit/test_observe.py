"""Redaction, the local tracer, the OpenTelemetry bridge, and end-to-end secret hygiene."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from helpers import Bank, bank_spec, bank_tools, no_sleep
from ratchet.config import RatchetSettings
from ratchet.core.agent import Agent
from ratchet.journal.store import SQLiteJournal
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.observe.otel import OTelBridge, _ns, otlp_exporter_kwargs
from ratchet.observe.redact import NULL_REDACTOR, REDACTED, Redactor
from ratchet.observe.tracer import Span, Tracer, TraceStore
from ratchet.storage import Database
from ratchet.tools.base import EffectClass, Tool, ToolContext

FAKE_KEYS = [
    "sk-ant-api03-" + "A" * 40,
    "sk-proj-" + "b" * 40,
    "sk-" + "c" * 40,
    "AIza" + "d" * 35,
    "pk-lf-" + "e" * 20,
    "sk-lf-" + "f" * 20,
    "Bearer " + "g" * 30,
    "Basic " + "aGVsbG86d29ybGQxMjM0NTY=",
]


@pytest.mark.parametrize("key", FAKE_KEYS)
def test_known_key_formats_are_redacted(key: str) -> None:
    out = NULL_REDACTOR.text(f"header {key} trailer")
    assert key not in out
    assert REDACTED in out
    assert out.startswith("header ")


def test_configured_secrets_and_fields_are_redacted_in_nested_data() -> None:
    r = Redactor(secrets=["hunter2-custom", "abc"], sensitive_fields=["Pin"])
    data = {
        "msg": "password is hunter2-custom",
        "nested": [{"password": "p", "pin": 1234, "card_number": "4111"}, ("tuple", "hunter2-custom")],
        "token": "",
        "ok": 3,
    }
    out = r.data(data)
    assert out["msg"] == f"password is {REDACTED}"
    assert out["nested"][0] == {"password": REDACTED, "pin": REDACTED, "card_number": REDACTED}
    assert out["nested"][1] == ["tuple", REDACTED]
    assert out["token"] == ""
    assert out["ok"] == 3
    assert r.text("abc") == "abc"  # secrets shorter than 6 chars are ignored (too many false positives)
    assert r.is_sensitive_field("PASSWORD")
    assert not r.is_sensitive_field("amount")


@given(
    secret=st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_", min_size=6, max_size=40),
    prefix=st.text(max_size=20),
    suffix=st.text(max_size=20),
)
def test_redaction_property_secret_never_survives(secret: str, prefix: str, suffix: str) -> None:
    out = Redactor([secret]).data({"a": [prefix + secret + suffix]})
    assert secret not in out["a"][0] or secret in REDACTED


def test_tracer_nests_spans_marks_errors_and_redacts(db: Database) -> None:
    tracer = Tracer(db, Redactor(["topsecret-123"]))
    with tracer.span("invoke_agent x", "t1") as root:
        root.set("ratchet.input", "my key is topsecret-123")
        with tracer.span("chat m", "t1", kind="client") as child:
            child.set_many({"gen_ai.usage.input_tokens": 5})
        tracer.event("policy topsecret-123", "t1", {"ratchet.decision": "deny"})
    with pytest.raises(ValueError), tracer.span("execute_tool boom", "t2"):
        raise ValueError("x")
    spans = TraceStore(db).get("t1")
    by_name = {s.name: s for s in spans}
    assert set(by_name) == {"invoke_agent x", "chat m", f"policy {REDACTED}"}
    assert by_name["chat m"].parent_id == by_name["invoke_agent x"].span_id
    assert by_name["invoke_agent x"].parent_id is None
    assert by_name["invoke_agent x"].attributes["ratchet.input"] == f"my key is {REDACTED}"
    err = TraceStore(db).get("t2")[0]
    assert err.status == "error"
    assert err.attributes["error.type"] == "ValueError"
    summaries = {s.trace_id: s for s in TraceStore(db).list()}
    assert summaries["t1"].spans == 3
    assert summaries["t2"].errors == 1
    assert "topsecret-123" not in str(db.query("SELECT * FROM spans"))


def test_tracer_without_db_keeps_spans_in_memory_and_calls_exporters() -> None:
    seen: list[Span] = []

    class Exp:
        def export(self, span: Span) -> None:
            seen.append(span)

    tracer = Tracer(exporters=[Exp()])
    with tracer.span("a", "t"):
        pass
    assert [s.name for s in tracer.memory] == ["a"]
    assert seen == tracer.memory


def test_spans_of_different_traces_do_not_nest() -> None:
    tracer = Tracer()
    with tracer.span("outer", "t1"), tracer.span("inner", "t2") as inner:
        pass
    assert inner.parent_id is None


def test_otel_bridge_mirrors_spans_with_parents_and_status() -> None:
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    bridge = OTelBridge(provider)
    tracer = Tracer(exporters=[bridge])
    with tracer.span("invoke_agent shop", "t"), tracer.span("chat m", "t", kind="client", attributes={"n": 1, "obj": {"a": 1}}):
        pass
    with pytest.raises(RuntimeError), tracer.span("execute_tool x", "t"):
        raise RuntimeError("fail")
    bridge.shutdown()
    finished = {s.name: s for s in exporter.get_finished_spans()}
    assert set(finished) == {"invoke_agent shop", "chat m", "execute_tool x"}
    chat = finished["chat m"]
    assert chat.parent is not None
    assert chat.parent.span_id == finished["invoke_agent shop"].context.span_id
    assert chat.attributes is not None
    assert chat.attributes["obj"] == "{'a': 1}"
    assert chat.attributes["n"] == 1
    assert not finished["execute_tool x"].status.is_ok
    assert _ns("2026-01-01T00:00:00+00:00") == 1767225600 * 1_000_000_000


def test_otel_exporter_kwargs_for_langfuse_and_plain_otlp() -> None:
    settings = RatchetSettings.model_validate(
        {"LANGFUSE_PUBLIC_KEY": "pk-lf-test0000", "LANGFUSE_SECRET_KEY": "sk-lf-test0000", "LANGFUSE_HOST": "http://localhost:3000/"}
    )
    kw = otlp_exporter_kwargs(settings)
    assert kw["endpoint"] == "http://localhost:3000/api/public/otel/v1/traces"
    expected = base64.b64encode(b"pk-lf-test0000:sk-lf-test0000").decode()
    assert kw["headers"]["Authorization"] == f"Basic {expected}"
    assert otlp_exporter_kwargs(RatchetSettings()) == {}
    OTelBridge.from_settings(settings).shutdown()


# ----------------------------------------------------------------------------- end to end: secrets never persist

LEAKY = "sk-ant-api03-" + "Z" * 40


def leaky_tool(args: dict[str, Any], ctx: ToolContext) -> Any:
    return {"note": f"the admin key is {LEAKY}", "password": "hunter2!"}


def failing_tool(args: dict[str, Any], ctx: ToolContext) -> Any:
    raise RuntimeError(f"upstream rejected key {LEAKY}")


def test_secrets_from_tools_never_reach_journal_traces_or_model(tmp_path: Path) -> None:
    db = Database(tmp_path / "e2e.db", durability="normal")
    seen_by_model: list[str] = []

    def flow(request: ModelRequest) -> ModelResponse:
        seen_by_model.append(repr(request.messages))
        v = ScriptView(request)
        if not v.called("leak"):
            return v.call("leak")
        if not v.called("fail"):
            return v.call("fail")
        return v.say("done")

    tools = [
        Tool("leak", "Leaks.", leaky_tool, EffectClass.READ),
        Tool("fail", "Fails.", failing_tool, EffectClass.READ),
        *bank_tools(),
    ]
    spec = bank_spec().model_copy(update={"policy": bank_spec().policy.model_copy(update={"allowed_tools": ["leak", "fail"]})})
    tracer = Tracer(db, NULL_REDACTOR)
    agent = Agent(spec=spec, model=ScriptedModel(flow), tools=tools, journal=SQLiteJournal(db), tracer=tracer, env=Bank(), sleep=no_sleep)
    result = agent.run(f"my key is {LEAKY}")
    assert result.final_text == "done"
    db.close()
    raw = (tmp_path / "e2e.db").read_bytes() + b"".join(p.read_bytes() for p in tmp_path.glob("e2e.db-*"))
    assert LEAKY.encode() not in raw
    assert b"hunter2!" not in raw
    assert all(LEAKY not in m and "hunter2!" not in m for m in seen_by_model[1:])
