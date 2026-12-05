"""MCP tools: effect classes from annotations, calls in-process and over a real stdio subprocess."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("mcp")

from mcp import StdioServerParameters

from helpers import no_sleep
from ratchet.core.agent import Agent
from ratchet.errors import ToolExecutionError, ToolTimeoutError
from ratchet.journal.store import RunStatus, SQLiteJournal
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.spec.model import HarnessSpec, PolicySpec
from ratchet.tools.base import EffectClass, ToolContext
from ratchet.tools.mcp import MCPToolset, effect_from_annotations, load_mcp_tools

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mcp_server.py"


def test_effect_from_annotations() -> None:
    a = SimpleNamespace
    assert effect_from_annotations(a(read_only_hint=True), trust=False) is EffectClass.IRREVERSIBLE
    assert effect_from_annotations(None, trust=True) is EffectClass.IRREVERSIBLE
    assert effect_from_annotations(a(read_only_hint=True), trust=True) is EffectClass.READ
    assert (
        effect_from_annotations(a(read_only_hint=None, idempotent_hint=True, destructive_hint=False), trust=True)
        is EffectClass.IDEMPOTENT_WRITE
    )
    assert (
        effect_from_annotations(a(read_only_hint=None, idempotent_hint=True, destructive_hint=True), trust=True) is EffectClass.IRREVERSIBLE
    )


@pytest.fixture
def server() -> Any:
    sys.path.insert(0, str(FIXTURE.parent))
    try:
        import mcp_server

        mcp_server.SENT.clear()
        yield mcp_server
    finally:
        sys.path.remove(str(FIXTURE.parent))


def test_in_process_server_untrusted_defaults_to_irreversible(server: Any) -> None:
    with MCPToolset(server.server) as ts:
        effects = {t.name: t.effect for t in ts.tools()}
        assert effects == dict.fromkeys(["get_weather", "send_message", "fail"], EffectClass.IRREVERSIBLE)


def test_in_process_server_calls_and_errors(server: Any) -> None:
    with MCPToolset(server.server, trust_annotations=True, prefix="w_", include=["get_weather", "send_message"]) as ts:
        tools = {t.name: t for t in ts.tools()}
        assert set(tools) == {"w_get_weather", "w_send_message"}
        assert tools["w_get_weather"].effect is EffectClass.READ
        assert tools["w_send_message"].effect is EffectClass.IRREVERSIBLE
        assert tools["w_get_weather"].parameters["required"] == ["city"]
        assert ts.call("get_weather", {"city": "Lisbon"}) == {"city": "Lisbon", "temp_c": 21}
        out = tools["w_send_message"].invoke({"to": "ana", "text": "hi"}, ToolContext("r", 1, "rk_abc"))
        assert "sent to ana" in str(out)
        assert server.SENT == ["ana:hi"]
        with pytest.raises(ToolExecutionError, match=r"MCP tool .fail. failed"):
            ts.call("fail", {})


def test_agent_runs_mcp_tools_end_to_end(server: Any) -> None:
    def flow(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        if not v.called("get_weather"):
            return v.call("get_weather", city="Porto")
        if not v.called("send_message"):
            return v.call("send_message", to="joao", text="sunny")
        return v.say("done")

    toolset, tools = load_mcp_tools(server.server, effects={"get_weather": "read", "send_message": EffectClass.IRREVERSIBLE})
    try:
        spec = HarnessSpec(name="mcp", instructions="x", policy=PolicySpec(allowed_tools=["get_weather", "send_message"]))
        result = Agent(spec=spec, model=ScriptedModel(flow), tools=tools, journal=SQLiteJournal(":memory:"), sleep=no_sleep).run("go")
    finally:
        toolset.close()
    assert result.status is RunStatus.COMPLETED
    assert server.SENT == ["joao:sunny"]
    sent = next(c for c in result.tool_calls if c.name == "send_message")
    assert sent.idempotency_key
    assert sent.idempotency_key.startswith("rk_")


@pytest.mark.slow
def test_stdio_subprocess_server() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(FIXTURE)])
    with MCPToolset(params, effects={"get_weather": "read"}, timeout_s=60) as ts:
        names = {t.name: t.effect for t in ts.tools()}
        assert names["get_weather"] is EffectClass.READ
        assert names["send_message"] is EffectClass.IRREVERSIBLE
        assert ts.call("get_weather", {"city": "Oslo"})["city"] == "Oslo"
        assert "sent to" in str(ts.call("send_message", {"to": "a", "text": "b"}, idempotency_key="rk_1"))


def test_connect_failure_is_reported() -> None:
    params = StdioServerParameters(command=sys.executable, args=["-c", "import sys; sys.exit(3)"])
    with pytest.raises((ToolExecutionError, ToolTimeoutError)):
        MCPToolset(params, timeout_s=10).connect()
