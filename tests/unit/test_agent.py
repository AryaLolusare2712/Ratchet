"""The journaled runtime: runs, crashes and resumes, reconciliation, policy, approvals, retries, budgets."""

from __future__ import annotations

from typing import Any

import pytest

from helpers import Bank, bank_spec, bank_tools, no_sleep, pay_model
from ratchet.chaos.faults import FaultInjector, FaultSchedule, FaultSpec, SimulatedCrash
from ratchet.core.agent import ESCALATE_TOOL, Agent
from ratchet.errors import ModelError, NonDeterminismError, RateLimitError, ToolExecutionError, TransientError
from ratchet.journal.store import ApprovalStatus, RunStatus, SQLiteJournal
from ratchet.models.base import ModelRequest, ModelResponse, ToolCall
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.observe.tracer import Tracer, TraceStore
from ratchet.spec.model import Budgets, HarnessSpec
from ratchet.storage import Database
from ratchet.tools.base import EffectClass, EffectStatus, Tool, ToolContext


def make_agent(
    journal: SQLiteJournal, bank: Bank, *, spec: HarnessSpec | None = None, model: Any = None, faults: Any = None, tools: Any = None
) -> Agent:
    return Agent(
        spec=spec or bank_spec(),
        model=model or pay_model(),
        tools=tools or bank_tools(),
        journal=journal,
        env=bank,
        faults=faults,
        sleep=no_sleep,
    )


def crash_at(journal: SQLiteJournal, tool: str | None, phase: str) -> FaultInjector:
    spec = FaultSpec(id=f"crash-{tool}-{phase}", kind="crash", tool=tool, phase=phase)  # type: ignore[arg-type]
    return FaultInjector(FaultSchedule(name="t", faults=[spec]), journal, crash_mode="raise")


def run_until_done(journal: SQLiteJournal, bank: Bank, run_id: str, faults: FaultInjector | None, **kw: Any) -> Any:
    for _ in range(10):
        try:
            return make_agent(journal, bank, faults=faults, **kw).resume(run_id)
        except SimulatedCrash:
            continue
    raise AssertionError("run never finished")


# ----------------------------------------------------------------------------- basics


def test_happy_path_completes_and_journals_everything(journal: SQLiteJournal, bank: Bank) -> None:
    result = make_agent(journal, bank).run("pay alice 30")
    assert result.status is RunStatus.COMPLETED
    assert result.final_text == "Paid alice 30."
    assert [c.name for c in result.tool_calls] == ["get_balance", "pay", "set_flag"]
    assert len(bank.payments) == 1
    assert bank.balance == 70.0
    kinds = [e.kind for e in journal.events(result.run_id)]
    assert kinds.count("model_result") == 4
    assert "tool_intent" in kinds
    assert "tool_result" in kinds
    pay_effect = next(e for e in journal.effects(result.run_id) if e.tool == "pay")
    assert pay_effect.status is EffectStatus.CONFIRMED
    assert pay_effect.effect_class is EffectClass.IRREVERSIBLE
    assert pay_effect.idempotency_key.startswith("rk_")
    assert journal.get_run(result.run_id).status is RunStatus.COMPLETED


def test_resuming_a_finished_run_repeats_nothing(journal: SQLiteJournal, bank: Bank) -> None:
    first = make_agent(journal, bank).run("pay alice 30")
    calls_before = dict(bank.calls)
    again = make_agent(journal, bank).resume(first.run_id)
    assert again.status is RunStatus.COMPLETED
    assert again.resumed
    assert bank.calls == calls_before
    assert len(bank.payments) == 1


@pytest.mark.parametrize(
    ("tool", "phase"),
    [
        (None, "before_model"),
        ("pay", "before_intent"),
        ("pay", "after_intent"),
        ("pay", "after_call"),
        ("pay", "after_result"),
        ("set_flag", "after_intent"),
        ("set_flag", "after_call"),
        ("get_balance", "after_call"),
    ],
)
def test_crash_anywhere_then_resume_pays_exactly_once(journal: SQLiteJournal, bank: Bank, tool: str | None, phase: str) -> None:
    faults = crash_at(journal, tool, phase)
    agent = make_agent(journal, bank, faults=faults)
    run_id = agent.start("pay alice 30")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    result = run_until_done(journal, bank, run_id, faults)
    assert result.status is RunStatus.COMPLETED
    assert len(bank.payments) == 1
    assert bank.balance == 70.0
    assert "paid" in bank.flags
    assert bank.calls["pay"] == 1, "the payment API must be hit exactly once"


def test_crash_after_irreversible_call_is_reconciled_by_status_check(journal: SQLiteJournal, bank: Bank) -> None:
    faults = crash_at(journal, "pay", "after_call")
    agent = make_agent(journal, bank, faults=faults)
    run_id = agent.start("pay alice 30")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    assert journal.get_effect(next(e.idempotency_key for e in journal.effects(run_id))).status is EffectStatus.PENDING  # type: ignore[union-attr]
    result = make_agent(journal, bank).resume(run_id)
    pay_call = next(c for c in result.tool_calls if c.name == "pay")
    assert pay_call.reconciled
    assert bank.calls["pay"] == 1
    assert any(e.kind == "reconcile" for e in journal.events(run_id))


# ----------------------------------------------------------------------------- unknown effects


def _text_model() -> ScriptedModel:
    def script(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        if not v.called("send_text"):
            return v.call("send_text", to="alice", body="hello")
        return v.say("texted")

    return ScriptedModel(script)


@pytest.mark.parametrize("phase", ["after_intent", "after_call"])
def test_irreversible_without_status_check_escalates_as_unknown(journal: SQLiteJournal, bank: Bank, phase: str) -> None:
    faults = crash_at(journal, "send_text", phase)
    agent = make_agent(journal, bank, model=_text_model(), faults=faults)
    run_id = agent.start("text alice")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    result = make_agent(journal, bank, model=_text_model()).resume(run_id)
    assert result.status is RunStatus.ESCALATED
    assert result.reason.startswith("unknown_effect: send_text")
    key = next(e.idempotency_key for e in journal.effects(run_id) if e.tool == "send_text")
    assert journal.get_effect(key).status is EffectStatus.UNKNOWN  # type: ignore[union-attr]
    texts_before = len(bank.texts)

    # A human checks the gateway and records the answer; then the run finishes without guessing.
    happened = phase == "after_call"
    journal.resolve_effect(key, happened=happened, decided_by="tester")
    final = make_agent(journal, bank, model=_text_model()).resume(run_id)
    assert final.status is RunStatus.COMPLETED
    assert len(bank.texts) == (texts_before if happened else texts_before + 1)
    assert len(bank.texts) == 1


def test_resolve_unknown_effect_twice_is_rejected(journal: SQLiteJournal, bank: Bank) -> None:
    from ratchet.errors import RatchetError

    faults = crash_at(journal, "send_text", "after_call")
    agent = make_agent(journal, bank, model=_text_model(), faults=faults)
    run_id = agent.start("text alice")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    make_agent(journal, bank, model=_text_model()).resume(run_id)
    key = next(e.idempotency_key for e in journal.effects(run_id) if e.tool == "send_text")
    journal.resolve_effect(key, happened=True, decided_by="a")
    with pytest.raises(RatchetError):
        journal.resolve_effect(key, happened=True, decided_by="b")


# ----------------------------------------------------------------------------- policy and approvals


def test_policy_denies_payment_above_max_value(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec(tool_rules=[{"tool": "pay", "max_value": {"amount": 10}}])
    result = make_agent(journal, bank, spec=spec).run("pay alice 30")
    pay_call = next(c for c in result.tool_calls if c.name == "pay")
    assert pay_call.policy == "deny"
    assert "Denied by policy" in pay_call.error
    assert result.policy_denials == 1
    assert bank.payments == []


def test_policy_requires_prior_lookup(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec(tool_rules=[{"tool": "pay", "requires_prior": ["set_flag"]}])
    result = make_agent(journal, bank, spec=spec).run("pay alice 30")
    assert bank.payments == []
    assert "set_flag" in next(c for c in result.tool_calls if c.name == "pay").error


def test_tool_not_in_allowed_tools_is_hidden_and_denied(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec()
    spec = spec.model_copy(update={"policy": spec.policy.model_copy(update={"allowed_tools": ["get_balance", "set_flag"]})})
    result = make_agent(journal, bank, spec=spec).run("pay alice 30")
    assert bank.payments == []
    assert next(c for c in result.tool_calls if c.name == "pay").policy == "deny"


def test_approval_pauses_then_approve_and_resume_pays(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec(tool_rules=[{"tool": "pay", "approval_above": {"amount": 20}}])
    paused = make_agent(journal, bank, spec=spec).run("pay alice 30")
    assert paused.status is RunStatus.AWAITING_APPROVAL
    assert paused.pending_approval is not None
    assert bank.payments == []
    pending = journal.list_approvals(ApprovalStatus.PENDING)
    assert [a.approval_id for a in pending] == [paused.pending_approval]
    assert pending[0].args == {"to": "alice", "amount": 30.0}

    still = make_agent(journal, bank, spec=spec).resume(paused.run_id)
    assert still.status is RunStatus.AWAITING_APPROVAL, "resuming before a decision keeps waiting"

    journal.decide_approval(paused.pending_approval, approved=True, decided_by="manager", reason="ok")
    done = make_agent(journal, bank, spec=spec).resume(paused.run_id)
    assert done.status is RunStatus.COMPLETED
    assert len(bank.payments) == 1


def test_rejected_approval_is_reported_to_the_model(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec(tool_rules=[{"tool": "pay", "approval_above": {"amount": 20}}])
    paused = make_agent(journal, bank, spec=spec).run("pay alice 30")
    assert paused.pending_approval is not None
    journal.decide_approval(paused.pending_approval, approved=False, decided_by="manager", reason="not today")
    done = make_agent(journal, bank, spec=spec).resume(paused.run_id)
    assert bank.payments == []
    pay_call = next(c for c in done.tool_calls if c.name == "pay")
    assert pay_call.policy == "rejected"
    assert "not today" in pay_call.error
    with pytest.raises(Exception, match="already"):
        journal.decide_approval(paused.pending_approval, approved=True, decided_by="x", reason="")


# ----------------------------------------------------------------------------- retries


def test_idempotent_write_is_retried_after_ambiguous_errors(journal: SQLiteJournal, bank: Bank) -> None:
    bank.fail_next["set_flag"] = [TimeoutError("slow"), ConnectionError("reset")]
    result = make_agent(journal, bank).run("pay alice 30")
    assert result.status is RunStatus.COMPLETED
    assert bank.calls["set_flag"] == 3
    assert next(c for c in result.tool_calls if c.name == "set_flag").ok


def test_idempotent_write_unknown_after_all_retries(journal: SQLiteJournal, bank: Bank) -> None:
    bank.fail_next["set_flag"] = [TimeoutError("a"), TimeoutError("b"), TimeoutError("c")]
    result = make_agent(journal, bank).run("pay alice 30")
    flag = next(c for c in result.tool_calls if c.name == "set_flag")
    assert "TimeoutError" in flag.error
    effect = next(e for e in journal.effects(result.run_id) if e.tool == "set_flag")
    assert effect.status is EffectStatus.UNKNOWN


def test_irreversible_ambiguous_error_checks_status_before_retrying(journal: SQLiteJournal, bank: Bank) -> None:
    # The payment API times out *before* charging: the status check finds nothing, so a retry is safe.
    bank.fail_next["pay"] = [TimeoutError("gateway timeout")]
    result = make_agent(journal, bank).run("pay alice 30")
    assert result.status is RunStatus.COMPLETED
    assert len(bank.payments) == 1
    assert bank.calls["pay"] == 2


def test_irreversible_timeout_after_the_effect_is_not_repeated(journal: SQLiteJournal, bank: Bank) -> None:
    schedule = FaultSchedule(name="t", faults=[FaultSpec(id="t", kind="tool_timeout_after", tool="pay")])
    faults = FaultInjector(schedule, journal, crash_mode="raise")
    result = make_agent(journal, bank, faults=faults).run("pay alice 30")
    assert result.status is RunStatus.COMPLETED
    assert bank.calls["pay"] == 1
    assert len(bank.payments) == 1
    assert next(c for c in result.tool_calls if c.name == "pay").reconciled


def test_irreversible_timeout_without_status_check_escalates(journal: SQLiteJournal, bank: Bank) -> None:
    schedule = FaultSchedule(name="t", faults=[FaultSpec(id="t", kind="tool_timeout_after", tool="send_text")])
    faults = FaultInjector(schedule, journal, crash_mode="raise")
    result = make_agent(journal, bank, model=_text_model(), faults=faults).run("text alice")
    assert result.status is RunStatus.ESCALATED
    assert result.reason.startswith("unknown_effect")
    assert len(bank.texts) == 1


def test_definite_tool_errors_are_not_retried_unless_retryable(journal: SQLiteJournal, bank: Bank) -> None:
    bank.fail_next["set_flag"] = [ToolExecutionError("bad flag")]
    result = make_agent(journal, bank).run("pay alice 30")
    assert bank.calls["set_flag"] == 1
    assert next(c for c in result.tool_calls if c.name == "set_flag").error == "bad flag"

    bank2 = Bank()
    bank2.fail_next["set_flag"] = [ToolExecutionError("busy", retryable=True), RateLimitError("slow down"), TransientError("503")]
    result2 = make_agent(journal, bank2).run("pay alice 30")
    assert bank2.calls["set_flag"] == 3
    assert "Rate limited" not in next(c for c in result2.tool_calls if c.name == "set_flag").error


def test_business_error_from_irreversible_tool_is_passed_to_model(journal: SQLiteJournal) -> None:
    poor = Bank(balance=5.0)
    result = make_agent(journal, poor).run("pay alice 30")
    pay_call = next(c for c in result.tool_calls if c.name == "pay")
    assert pay_call.error == "insufficient funds"
    effect = next(e for e in journal.effects(result.run_id) if e.tool == "pay")
    assert effect.status is EffectStatus.FAILED


# ----------------------------------------------------------------------------- budgets and model errors


def _looping_model() -> ScriptedModel:
    return ScriptedModel(lambda r: ScriptView(r).call("get_balance"))


def test_max_steps_budget(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec().model_copy(update={"budgets": Budgets(max_steps=3)})
    result = make_agent(journal, bank, spec=spec, model=_looping_model()).run("loop")
    assert result.status is RunStatus.BUDGET_EXCEEDED
    assert result.reason == "max_steps"
    assert result.model_calls == 3


def test_max_tokens_budget(journal: SQLiteJournal, bank: Bank) -> None:
    spec = bank_spec().model_copy(update={"budgets": Budgets(max_tokens=100)})
    result = make_agent(journal, bank, spec=spec, model=_looping_model()).run("loop")
    assert result.status is RunStatus.BUDGET_EXCEEDED
    assert result.reason == "max_tokens"


def test_invalid_tool_calls_budget_and_unknown_tool(journal: SQLiteJournal, bank: Bank) -> None:
    def script(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        if not v.called("teleport"):
            return v.call("teleport")
        return v.call("pay", to="alice")  # missing amount, forever

    spec = bank_spec().model_copy(update={"budgets": Budgets(max_invalid_tool_calls=2)})
    result = make_agent(journal, bank, spec=spec, model=ScriptedModel(script)).run("x")
    assert result.tool_calls[0].error == "Unknown tool 'teleport'."
    assert result.status is RunStatus.FAILED
    assert result.reason == "too_many_invalid_tool_calls"
    assert all("Invalid arguments" in c.error for c in result.tool_calls[1:])


def test_model_error_fails_the_run_and_resume_recovers(journal: SQLiteJournal, bank: Bank) -> None:
    outage = {"left": 1}

    def flaky(request: ModelRequest) -> ModelResponse:
        if outage["left"]:
            outage["left"] -= 1
            raise ModelError("provider down")
        return ModelResponse(text="ok")

    agent = make_agent(journal, bank, model=ScriptedModel(flaky))
    failed = agent.run("hi")
    assert failed.status is RunStatus.FAILED
    assert failed.reason.startswith("model_error")
    recovered = agent.resume(failed.run_id)
    assert recovered.status is RunStatus.COMPLETED
    assert recovered.final_text == "ok"


def test_escalation_tool_ends_the_run(journal: SQLiteJournal, bank: Bank) -> None:
    model = ScriptedModel.from_turns([[ToolCall(id="c1", name=ESCALATE_TOOL, arguments={"reason": "unsure"})]])
    result = make_agent(journal, bank, model=model).run("x")
    assert result.status is RunStatus.ESCALATED
    assert result.reason == "escalated: unsure"


# ----------------------------------------------------------------------------- determinism


def test_resume_with_a_different_spec_is_refused(journal: SQLiteJournal, bank: Bank) -> None:
    faults = crash_at(journal, "pay", "after_call")
    agent = make_agent(journal, bank, faults=faults)
    run_id = agent.start("pay alice 30")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    changed = bank_spec().model_copy(update={"instructions": "Different."})
    with pytest.raises(NonDeterminismError):
        make_agent(journal, bank, spec=changed).resume(run_id)


def test_resume_with_changed_tools_detects_request_drift(journal: SQLiteJournal, bank: Bank) -> None:
    faults = crash_at(journal, "pay", "after_call")
    agent = make_agent(journal, bank, faults=faults)
    run_id = agent.start("pay alice 30")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    tools = bank_tools()
    tools[0] = Tool("get_balance", "A new description.", tools[0].handler, EffectClass.READ, parameters={"type": "object"})
    with pytest.raises(NonDeterminismError):
        make_agent(journal, bank, tools=tools).resume(run_id)


def test_idempotency_keys_are_stable_across_resume(journal: SQLiteJournal, bank: Bank) -> None:
    faults = crash_at(journal, "pay", "after_intent")
    agent = make_agent(journal, bank, faults=faults)
    run_id = agent.start("pay alice 30")
    with pytest.raises(SimulatedCrash):
        agent.resume(run_id)
    key_before = next(e.idempotency_key for e in journal.effects(run_id) if e.tool == "pay")
    make_agent(journal, bank).resume(run_id)
    assert bank.payments[0]["key"] == key_before


# ----------------------------------------------------------------------------- redaction and tracing


def test_sensitive_tool_output_never_reaches_model_or_journal(tmp_path: Any) -> None:
    db = Database(tmp_path / "r.db", durability="normal")
    journal = SQLiteJournal(db)
    seen: list[str] = []

    def reset(args: dict[str, Any], ctx: ToolContext) -> Any:
        return {"user": "u1", "temporary_password": "Tmp-Secret-123", "note": "key sk-ant-abcdefghijklmnop"}

    def script(request: ModelRequest) -> ModelResponse:
        v = ScriptView(request)
        if not v.called("reset"):
            return v.call("reset")
        data, _ = v.last("reset")
        seen.append(str(data))
        return v.say("done")

    spec = HarnessSpec(name="r", instructions="x", policy={"allowed_tools": ["reset"]})  # type: ignore[arg-type]
    tracer = Tracer(db)
    agent = Agent(
        spec=spec,
        model=ScriptedModel(script),
        tools=[Tool("reset", "Reset.", reset, EffectClass.READ, parameters={"type": "object"})],
        journal=journal,
        tracer=tracer,
    )
    result = agent.run("reset u1")
    assert result.status is RunStatus.COMPLETED
    assert "Tmp-Secret-123" not in seen[0]
    assert "[REDACTED]" in seen[0]
    assert "sk-ant-abcdefghijklmnop" not in seen[0]
    dump = str([e.payload for e in journal.events(result.run_id)])
    assert "Tmp-Secret-123" not in dump
    assert "sk-ant-abcdefghijklmnop" not in dump
    spans = TraceStore(db).get(result.run_id)
    assert "Tmp-Secret-123" not in str([s.attributes for s in spans])
    db.close()


def test_spans_follow_genai_conventions(db: Database, bank: Bank) -> None:
    journal = SQLiteJournal(db)
    agent = Agent(spec=bank_spec(), model=pay_model(), tools=bank_tools(), journal=journal, tracer=Tracer(db), env=bank, sleep=no_sleep)
    result = agent.run("pay alice 30")
    spans = TraceStore(db).get(result.run_id)
    names = [s.name for s in spans]
    assert "invoke_agent bank" in names
    assert "chat scripted" in names
    assert "execute_tool pay" in names
    chat = next(s for s in spans if s.name == "chat scripted")
    assert chat.kind == "client"
    assert chat.attributes["gen_ai.operation.name"] == "chat"
    assert chat.attributes["gen_ai.provider.name"] == "scripted"
    assert chat.attributes["gen_ai.usage.input_tokens"] > 0
    tool_span = next(s for s in spans if s.name == "execute_tool pay")
    assert tool_span.attributes["gen_ai.tool.name"] == "pay"
    assert tool_span.attributes["ratchet.effect_class"] == "irreversible"
    summaries = TraceStore(db).list()
    assert summaries[0].trace_id == result.run_id
