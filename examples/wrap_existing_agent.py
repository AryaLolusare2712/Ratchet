"""Wrap an existing agent with Ratchet.

You already have a prompt and some Python functions that talk to real systems
(here: a tiny invoicing service). This file shows the few lines needed to run
them on Ratchet's journaled runtime, then simulates a crash right after the
invoice was sent and resumes the run: the invoice is not sent twice.

Run it offline (no API key needed):

    uv run python examples/wrap_existing_agent.py

Or with a real model (needs the matching extra and API key):

    uv run python examples/wrap_existing_agent.py --provider anthropic
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ratchet import (
    Agent,
    EffectClass,
    HarnessSpec,
    ModelRequest,
    ModelResponse,
    PolicySpec,
    ScriptedModel,
    ScriptView,
    SQLiteJournal,
    StatusCheckResult,
    ToolContext,
    ToolRule,
    create_provider,
    load_settings,
    tool,
)
from ratchet.chaos import FaultInjector, FaultSchedule, FaultSpec, SimulatedCrash

# --------------------------------------------------------------------------- your existing code


class InvoiceService:
    """Stands in for your billing API. It deduplicates by idempotency key, like most payment APIs."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def send(self, customer_id: str, amount: float, idempotency_key: str | None = None) -> dict[str, Any]:
        for inv in self.sent:
            if idempotency_key and inv["key"] == idempotency_key:
                return inv
        inv = {"invoice_id": f"inv_{len(self.sent) + 1}", "customer_id": customer_id, "amount": amount, "key": idempotency_key}
        self.sent.append(inv)
        return inv

    def find(self, idempotency_key: str) -> dict[str, Any] | None:
        return next((i for i in self.sent if i["key"] == idempotency_key), None)


EXISTING_PROMPT = "You are a billing assistant. Look up the customer's balance, then send them one invoice for it."
BALANCES = {"C042": 129.50}
billing = InvoiceService()

# --------------------------------------------------------------------------- the Ratchet wrapper


class CustomerArgs(BaseModel):
    customer_id: str


class InvoiceArgs(BaseModel):
    customer_id: str
    amount: float


@tool(effect=EffectClass.READ, args_model=CustomerArgs)
def get_balance(customer_id: str) -> dict[str, Any]:
    """Return the open balance of a customer."""
    return {"customer_id": customer_id, "balance": BALANCES[customer_id]}


def invoice_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    """Ask the billing API whether an invoice with this key exists (used after a crash)."""
    found = billing.find(key)
    return StatusCheckResult(found=found is not None, result=found)


@tool(effect=EffectClass.IRREVERSIBLE, args_model=InvoiceArgs, status_check=invoice_status)
def send_invoice(customer_id: str, amount: float, ctx: ToolContext) -> dict[str, Any]:
    """Send an invoice. Irreversible: the customer receives it."""
    return billing.send(customer_id, amount, idempotency_key=ctx.idempotency_key)


SPEC = HarnessSpec(
    name="billing",
    instructions=EXISTING_PROMPT,
    policy=PolicySpec(
        allowed_tools=["get_balance", "send_invoice"],
        tool_rules=[ToolRule(tool="send_invoice", max_calls_per_run=1, requires_prior=["get_balance"], approval_above={"amount": 1000})],
    ),
)


def offline_model(request: ModelRequest) -> ModelResponse:
    """A deterministic stand-in for a model so the example runs without an API key."""
    v = ScriptView(request)
    if not v.called("get_balance"):
        return v.call("get_balance", customer_id="C042")
    balance, _ = v.last("get_balance")
    if not v.called("send_invoice"):
        return v.call("send_invoice", customer_id="C042", amount=balance["balance"])
    return v.say(f"Sent C042 an invoice for ${balance['balance']:.2f}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", default="scripted", help="scripted (default), anthropic, openai, gemini, openai_compatible")
    args = parser.parse_args()
    model = ScriptedModel(offline_model) if args.provider == "scripted" else create_provider(load_settings(), provider=args.provider)

    with tempfile.TemporaryDirectory() as tmp:
        journal = SQLiteJournal(Path(tmp) / "ratchet.db")
        # Crash right after the invoice API returned, before Ratchet saved the result.
        crash = FaultInjector(
            FaultSchedule(name="demo", faults=[FaultSpec(id="crash", kind="crash", tool="send_invoice", phase="after_call")]),
            journal,
            crash_mode="raise",
        )
        agent = Agent(spec=SPEC, model=model, tools=[get_balance, send_invoice], journal=journal, faults=crash)
        run_id = agent.start("Invoice customer C042 for their open balance.")
        try:
            agent.resume(run_id)
        except SimulatedCrash:
            print(f"Crashed after sending the invoice (invoices sent so far: {len(billing.sent)}).")

        # A new process would do exactly this: build the agent again and resume the run by its ID.
        agent = Agent(spec=SPEC, model=model, tools=[get_balance, send_invoice], journal=journal)
        result = agent.resume(run_id)
        print(f"Resumed: {result.status.value}. {result.final_text}")
        print(f"Invoices sent in total: {len(billing.sent)}")
        for call in result.tool_calls:
            print(f"  {call.name}: {'reconciled from the status check' if call.reconciled else 'executed'}")
        journal.db.close()
    assert len(billing.sent) == 1, "the invoice must be sent exactly once"


if __name__ == "__main__":
    main()
