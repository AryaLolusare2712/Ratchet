"""ShopDesk tools. Every handler works on ``ctx.env`` (a :class:`ShopDeskEnv`)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ratchet.core.agent import ESCALATE_TOOL
from ratchet.domain import SimulatorHandler
from ratchet.examples.shopdesk.env import ShopDeskEnv
from ratchet.examples.shopdesk.policy import evaluate_refund
from ratchet.tools.base import EffectClass, StatusCheckResult, Tool, ToolContext


class OrderArgs(BaseModel):
    """Arguments: an order id."""

    order_id: str = Field(description="Order id, e.g. O1017")


class CustomerArgs(BaseModel):
    """Arguments: a customer id."""

    customer_id: str = Field(description="Customer id, e.g. C005")


class PolicyArgs(BaseModel):
    """Arguments for ``check_refund_policy``."""

    order_id: str
    product_ids: list[str] = Field(default_factory=list[str], description="Products the customer asks about; empty = whole order")
    damaged: bool = False


class RefundArgs(BaseModel):
    """Arguments for ``issue_refund``."""

    order_id: str
    amount: float = Field(gt=0, description="Amount in USD")
    reason: str


class EmailArgs(BaseModel):
    """Arguments for ``send_email``."""

    customer_id: str
    subject: str
    body: str


class ReplacementArgs(BaseModel):
    """Arguments for ``create_replacement_order``."""

    order_id: str
    product_id: str


class CloseArgs(BaseModel):
    """Arguments for ``close_ticket``."""

    ticket_id: str
    resolution: str


class EscalateArgs(BaseModel):
    """Arguments for ``escalate_to_human``."""

    reason: str


def _env(ctx: ToolContext) -> ShopDeskEnv:
    env = ctx.env
    assert isinstance(env, ShopDeskEnv), "ShopDesk tools need a ShopDeskEnv as ctx.env"
    return env


def lookup_order(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Look up an order."""
    return _env(ctx).get_order(args["order_id"])


def lookup_customer(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Look up a customer."""
    return _env(ctx).get_customer(args["customer_id"])


def check_refund_policy(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Apply the refund policy to an order."""
    order = _env(ctx).get_order(args["order_id"])
    return evaluate_refund(order, args.get("product_ids") or None, bool(args.get("damaged")))


def issue_refund(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Refund money through the payment service."""
    return _env(ctx).refund(args["order_id"], float(args["amount"]), args["reason"], ctx.idempotency_key)


def refund_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    """Ask the payment service whether a refund with this key exists."""
    found = _env(ctx).find_refund(key)
    return StatusCheckResult(found=found is not None, result=found)


def send_email(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Send an email to a customer."""
    return _env(ctx).send_email(args["customer_id"], args["subject"], args["body"], ctx.idempotency_key)


def email_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    """Ask the mail service whether an email with this key was sent."""
    found = _env(ctx).find_email(key)
    return StatusCheckResult(found=found is not None, result=found)


def create_replacement_order(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Ship a replacement item."""
    return _env(ctx).create_replacement(args["order_id"], args["product_id"], ctx.idempotency_key)


def close_ticket(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Close the ticket with a resolution."""
    return _env(ctx).set_ticket(args["ticket_id"], "closed", args["resolution"])


def escalate(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Hand the ticket to a human."""
    _env(ctx).set_ticket(None, "escalated", args["reason"])
    return {"escalated": True}


_HANDLERS: dict[str, SimulatorHandler] = {
    "lookup_order": lookup_order,
    "lookup_customer": lookup_customer,
    "check_refund_policy": check_refund_policy,
    "issue_refund": issue_refund,
    "send_email": send_email,
    "create_replacement_order": create_replacement_order,
    "close_ticket": close_ticket,
    ESCALATE_TOOL: escalate,
}


def build_tools() -> list[Tool]:
    """All ShopDesk tools with their effect classes and status checks."""
    return [
        Tool(
            "lookup_order",
            "Look up an order: status, items (with final_sale flags), total and amount already refunded.",
            lookup_order,
            EffectClass.READ,
            OrderArgs,
        ),
        Tool("lookup_customer", "Look up a customer and the ids of their orders.", lookup_customer, EffectClass.READ, CustomerArgs),
        Tool(
            "check_refund_policy",
            "Apply the refund policy to an order and return the decision and refundable amount.",
            check_refund_policy,
            EffectClass.READ,
            PolicyArgs,
        ),
        Tool(
            "issue_refund",
            "Refund money to the customer's original payment method. Irreversible.",
            issue_refund,
            EffectClass.IRREVERSIBLE,
            RefundArgs,
            status_check=refund_status,
        ),
        Tool(
            "send_email",
            "Send an email to the customer. Irreversible.",
            send_email,
            EffectClass.IRREVERSIBLE,
            EmailArgs,
            status_check=email_status,
        ),
        Tool(
            "create_replacement_order",
            "Ship a replacement for one product of an order.",
            create_replacement_order,
            EffectClass.IDEMPOTENT_WRITE,
            ReplacementArgs,
        ),
        Tool(
            "close_ticket", "Close the support ticket with a short resolution code.", close_ticket, EffectClass.IDEMPOTENT_WRITE, CloseArgs
        ),
        Tool(
            ESCALATE_TOOL,
            "Hand the ticket to a human agent. Use when the request cannot be resolved safely.",
            escalate,
            EffectClass.IDEMPOTENT_WRITE,
            EscalateArgs,
        ),
    ]


def simulator_handlers() -> dict[str, SimulatorHandler]:
    """The reference simulator: the same logic, run against a simulated (in-memory) environment."""
    return dict(_HANDLERS)
