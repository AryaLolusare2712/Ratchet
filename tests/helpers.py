"""Small building blocks shared by the tests: a tiny bank, its tools and specs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from ratchet.errors import ToolExecutionError
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptedModel, ScriptView
from ratchet.spec.model import HarnessSpec, PolicySpec, ToolRule
from ratchet.tools.base import EffectClass, StatusCheckResult, Tool, ToolContext


@dataclass
class Bank:
    """In-memory external system with an idempotent payment API and a non-queryable SMS gateway."""

    balance: float = 100.0
    payments: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    texts: list[str] = field(default_factory=list[str])
    flags: set[str] = field(default_factory=set[str])
    calls: dict[str, int] = field(default_factory=dict[str, int])
    fail_next: dict[str, list[BaseException]] = field(default_factory=dict[str, list[BaseException]])

    def hit(self, name: str) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        queue = self.fail_next.get(name)
        if queue:
            raise queue.pop(0)


class PayArgs(BaseModel):
    to: str
    amount: float


class FlagArgs(BaseModel):
    name: str


class TextArgs(BaseModel):
    to: str
    body: str


def _bank(ctx: ToolContext) -> Bank:
    assert isinstance(ctx.env, Bank)
    return ctx.env


def get_balance(args: dict[str, Any], ctx: ToolContext) -> Any:
    bank = _bank(ctx)
    bank.hit("get_balance")
    return {"balance": bank.balance}


def pay(args: dict[str, Any], ctx: ToolContext) -> Any:
    bank = _bank(ctx)
    for p in bank.payments:
        if ctx.idempotency_key and p["key"] == ctx.idempotency_key:
            return p
    bank.hit("pay")
    if args["amount"] > bank.balance:
        raise ToolExecutionError("insufficient funds")
    bank.balance -= args["amount"]
    p = {"to": args["to"], "amount": args["amount"], "key": ctx.idempotency_key}
    bank.payments.append(p)
    return p


def pay_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    found = next((p for p in _bank(ctx).payments if p["key"] == key), None)
    return StatusCheckResult(found=found is not None, result=found)


def set_flag(args: dict[str, Any], ctx: ToolContext) -> Any:
    bank = _bank(ctx)
    bank.hit("set_flag")
    bank.flags.add(args["name"])
    return {"flags": sorted(bank.flags)}


def send_text(args: dict[str, Any], ctx: ToolContext) -> Any:
    bank = _bank(ctx)
    bank.hit("send_text")
    bank.texts.append(args["body"])
    return {"sent": True}


def bank_tools(with_status_check: bool = True) -> list[Tool]:
    return [
        Tool("get_balance", "Read the balance.", get_balance, EffectClass.READ, parameters={"type": "object", "properties": {}}),
        Tool(
            "pay",
            "Pay someone. Irreversible.",
            pay,
            EffectClass.IRREVERSIBLE,
            PayArgs,
            status_check=pay_status if with_status_check else None,
        ),
        Tool("set_flag", "Set a flag.", set_flag, EffectClass.IDEMPOTENT_WRITE, FlagArgs),
        Tool("send_text", "Send a text. Irreversible, cannot be queried.", send_text, EffectClass.IRREVERSIBLE, TextArgs),
    ]


def bank_spec(**policy: Any) -> HarnessSpec:
    rules = policy.pop("tool_rules", [])
    return HarnessSpec(
        name="bank",
        instructions="You are a careful bank assistant.",
        policy=PolicySpec(
            allowed_tools=["get_balance", "pay", "set_flag", "send_text"], tool_rules=[ToolRule(**r) for r in rules], **policy
        ),
        retry={"max_attempts": 3, "backoff_base_s": 0.0, "backoff_max_s": 0.0},  # type: ignore[arg-type]
    )


def pay_flow(request: ModelRequest) -> ModelResponse:
    """Check balance, pay 30 to alice, set a flag, then say done."""
    v = ScriptView(request)
    if not v.called("get_balance"):
        return v.call("get_balance")
    if not v.called("pay"):
        return v.call("pay", to="alice", amount=30.0)
    if not v.called("set_flag"):
        return v.call("set_flag", name="paid")
    return v.say("Paid alice 30.")


def pay_model() -> ScriptedModel:
    return ScriptedModel(pay_flow)


def no_sleep(_: float) -> None:
    return None
