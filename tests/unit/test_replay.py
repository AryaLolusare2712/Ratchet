"""Record-and-replay sandbox, including the guarantee that real tools never run during replay."""

from __future__ import annotations

from typing import Any

import pytest

from helpers import Bank, bank_spec, bank_tools, no_sleep, pay_model
from ratchet.core.agent import Agent
from ratchet.errors import ReplayDivergedError, ReplaySafetyError
from ratchet.journal.store import RunStatus, SQLiteJournal
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.observe.redact import Redactor
from ratchet.replay.sandbox import (
    RecordedCall,
    Recording,
    RecordingStore,
    ReplayStats,
    ReplaySummary,
    call_key,
    recording_from_run,
    replay_guard,
    replay_tools,
)
from ratchet.storage import Database
from ratchet.tools.base import ToolContext, replay_active


def record_pay_run(journal: SQLiteJournal, bank: Bank) -> str:
    result = Agent(spec=bank_spec(), model=pay_model(), tools=bank_tools(), journal=journal, env=bank, sleep=no_sleep).run("pay alice 30")
    assert result.status is RunStatus.COMPLETED
    return result.run_id


def replay(
    recording: Recording, model: ScriptedModel, simulator: dict[str, Any] | None = None, sim_env: Any = None
) -> tuple[Any, ReplayStats]:
    tools, replayer = replay_tools(bank_tools(), recording, simulator or {}, sim_env)
    with SQLiteJournal(":memory:") as journal:
        agent = Agent(spec=bank_spec(), model=model, tools=tools, journal=journal, sleep=no_sleep)
        with replay_guard():
            result = agent.run("pay alice 30")
    return result, replayer.finish()


def test_recording_contains_every_allowed_call_redacted(journal: SQLiteJournal, bank: Bank) -> None:
    run_id = record_pay_run(journal, bank)
    rec = recording_from_run(journal, run_id, Redactor(sensitive_fields=["to"]))
    assert [c.tool for c in rec.calls] == ["get_balance", "pay", "set_flag"]
    pay_call = rec.calls[1]
    assert pay_call.args["to"] == "[REDACTED]"
    assert pay_call.result["to"] == "[REDACTED]"


def test_recording_skips_policy_denied_calls(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec(tool_rules=[{"tool": "pay", "max_value": {"amount": 1}}])

    def flow(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        return v.call("pay", to="bob", amount=5.0) if not v.called("pay") else v.say("could not pay")

    run = Agent(spec=spec, model=ScriptedModel(flow), tools=bank_tools(), journal=journal, env=bank, sleep=no_sleep).run("pay bob")
    assert run.policy_denials == 1
    assert recording_from_run(journal, run.run_id).calls == []


def test_identical_replay_hits_the_recording_and_never_touches_the_bank(journal: SQLiteJournal, bank: Bank) -> None:
    rec = recording_from_run(journal, record_pay_run(journal, bank))
    calls_before = dict(bank.calls)
    result, stats = replay(rec, pay_model())
    assert result.status is RunStatus.COMPLETED
    assert result.final_text == "Paid alice 30."
    assert stats.recorded_hits == 3
    assert stats.simulated == 0
    assert not stats.diverged
    assert stats.unmatched_recorded == 0
    assert bank.calls == calls_before
    assert len(bank.payments) == 1


def test_unrecorded_call_without_simulator_diverges(journal: SQLiteJournal, bank: Bank) -> None:
    rec = recording_from_run(journal, record_pay_run(journal, bank))

    def different(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        return v.call("pay", to="mallory", amount=99.0) if not v.called("pay") else v.say("done")

    result, stats = replay(rec, ScriptedModel(different))
    assert result.status is RunStatus.DIVERGED
    assert stats.diverged
    assert "mallory" in stats.divergence
    assert stats.unmatched_recorded == 3
    assert len(bank.payments) == 1


def test_unrecorded_call_uses_the_simulator_and_side_effects_stay_consistent(journal: SQLiteJournal, bank: Bank) -> None:
    rec = recording_from_run(journal, record_pay_run(journal, bank))
    sim_bank = Bank()
    simulator = {
        "pay": lambda args, ctx: (ctx.env.payments.append(args), {"ok": True})[1],
        "set_flag": lambda args, ctx: ctx.env.flags.add(args["name"]),
        "send_text": lambda args, ctx: ctx.env.texts.append(args["body"]),
    }

    def with_text(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        if not v.called("get_balance"):
            return v.call("get_balance")
        if not v.called("pay"):
            return v.call("pay", to="alice", amount=30.0)
        if not v.called("send_text"):
            return v.call("send_text", to="alice", body="paid")
        return v.say("ok")

    result, stats = replay(rec, ScriptedModel(with_text), simulator, sim_bank)
    assert result.status is RunStatus.COMPLETED
    assert stats.recorded_hits == 2
    assert stats.simulated == 1
    assert stats.unmatched_recorded == 1
    # The recorded pay was mirrored into the simulated env; the new text went only to the simulator.
    assert sim_bank.payments == [{"to": "alice", "amount": 30.0}]
    assert sim_bank.texts == ["paid"]
    assert bank.texts == []


def test_recorded_errors_are_replayed_as_errors() -> None:
    rec = Recording("r", [RecordedCall("get_balance", {}, None, error="bank offline")])
    tools, replayer = replay_tools(bank_tools(), rec, {}, None)
    balance = next(t for t in tools if t.name == "get_balance")
    with replay_guard(), pytest.raises(Exception, match="bank offline"):
        balance.invoke({}, ToolContext("r", 0, None))
    assert replayer.finish().recorded_hits == 1


def test_real_tools_refuse_to_run_inside_replay(bank: Bank) -> None:
    real = bank_tools()[1]
    assert not replay_active()
    with replay_guard():
        assert replay_active()
        with pytest.raises(ReplaySafetyError):
            real.invoke({"to": "x", "amount": 1.0}, ToolContext("r", 0, "k", env=bank))
    assert not replay_active()
    assert bank.payments == []


def test_stand_ins_hold_no_reference_to_real_handlers_or_status_checks() -> None:
    real = bank_tools()
    stand_ins, _ = replay_tools(real, Recording("r", []), {}, None)
    for r, s in zip(real, stand_ins, strict=True):
        assert s.sandboxed
        assert s.status_check is None
        assert s.handler is not r.handler
        assert (s.name, s.effect, s.parameters) == (r.name, r.effect, r.parameters)


def test_a_replay_agent_given_real_tools_cannot_reach_the_bank(bank: Bank) -> None:
    """Even a mis-wired replay (real tools passed in) is stopped by the guard, not by convention."""
    with SQLiteJournal(":memory:") as journal:
        agent = Agent(spec=bank_spec(), model=pay_model(), tools=bank_tools(), journal=journal, env=bank, sleep=no_sleep)
        with replay_guard(), pytest.raises(ReplaySafetyError):
            agent.run("pay alice 30")
    assert bank.payments == []
    assert bank.calls == {}


def test_diverged_error_type() -> None:
    tools, _ = replay_tools(bank_tools(), Recording("r", []), {}, None)
    with replay_guard(), pytest.raises(ReplayDivergedError):
        tools[0].invoke({}, ToolContext("r", 0, None))


def test_call_key_ignores_redacted_secret_differences() -> None:
    red = Redactor(secrets=["secret-value-1"])
    assert call_key("t", {"password": "a"}, red) == call_key("t", {"password": "b"}, red)
    assert call_key("t", {"x": 1}, red) != call_key("t", {"x": 2}, red)


def test_recording_store_round_trip(db: Database) -> None:
    store = RecordingStore(db)
    assert store.get("s", "t1") is None
    assert store.tasks("s") == []
    rec = Recording("run1", [RecordedCall("get_balance", {}, {"balance": 1})])
    store.save("s", "t1", 1, rec)
    store.save("s", "t1", 2, rec)  # replaces
    assert store.get("s", "t1") == rec
    assert store.tasks("s") == ["t1"]


def test_replay_summary() -> None:
    s = ReplaySummary()
    s.add(ReplayStats(recorded_hits=2, simulated=1))
    s.add(ReplayStats(diverged=True, divergence="x"))
    assert (s.replays, s.diverged, s.recorded_hits, s.simulated, s.divergences) == (2, 1, 2, 1, ["x"])
