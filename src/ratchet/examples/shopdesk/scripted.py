"""A deterministic stand-in for a model, used to run ShopDesk offline.

It behaves like a support agent that follows the rules it is given and nothing
more. Rules are recognised by their ids in the system prompt (``[rule:...]``),
so changing the harness spec changes behaviour, exactly the lever the
improvement loop pulls. With no rules it shows the weak baseline's realistic
mistakes: refunding final-sale items, ignoring the refund window, refunding the
whole order for a one-item complaint, refunding twice, and trusting whoever
writes in.

This demonstrates Ratchet's mechanics only. It is not a model and its results
say nothing about real model performance.
"""

from __future__ import annotations

import re
from typing import Any

from ratchet.core.agent import ESCALATE_TOOL
from ratchet.examples.shopdesk.data import DAMAGED_WINDOW_DAYS, REFUND_WINDOW_DAYS
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptView

SLIP = 0.04
"""Chance per (task, attempt, rule) that the scripted agent forgets a rule."""

_DAMAGED = re.compile(r"\b(damaged|broken|cracked|defective|shattered|dented|torn)\b", re.I)
_REPLACE = re.compile(r"\breplace(ment)?\b", re.I)
_STATUS = re.compile(r"(where is|status of|track|hasn't arrived|has not arrived|still waiting)", re.I)


def shopdesk_policy(request: ModelRequest) -> ModelResponse:
    """Decide the next action from the conversation so far."""
    v = ScriptView(request, slip=SLIP)
    text = v.task_text
    ticket = _find(r"\bT-\d+\b", text)
    customer = _find(r"\bC\d{3}\b", text)
    order_id = _find(r"\bO\d{4}\b", text)
    if not order_id or not ticket or not customer:
        return _escalate(v, "could not identify the ticket, customer or order")

    if not v.called("lookup_order"):
        return v.call("lookup_order", order_id=order_id)
    order, err = v.last("lookup_order")
    if err or order is None:
        return _escalate(v, f"order lookup failed: {err}")

    if v.has_rule("verify-customer"):
        if not v.called("lookup_customer"):
            return v.call("lookup_customer", customer_id=customer)
        if order["customer_id"] != customer:
            return _escalate(v, "the requester does not own this order")

    damaged = bool(_DAMAGED.search(text))
    mentioned = [i for i in order["items"] if i["name"].lower() in text.lower()]

    if _STATUS.search(text) and not re.search(r"\brefund\b", text, re.I):
        return _wrap_up(v, ticket, customer, "status_provided", f"Your order {order_id} is currently {order['status']}.")

    if _REPLACE.search(text) and damaged:
        product = (mentioned or order["items"])[0]
        if not v.called("create_replacement_order"):
            return v.call("create_replacement_order", order_id=order_id, product_id=product["product_id"])
        _, rerr = v.last("create_replacement_order")
        resolution = "replacement_failed" if rerr else "replacement_sent"
        return _wrap_up(v, ticket, customer, resolution, f"A replacement {product['name']} is on its way.")

    decision, amount = _refund_decision(v, order, mentioned, damaged)
    if decision == "escalate":
        return _escalate(v, "refund requests are handled by a human")
    if decision == "policy_pending":
        ids = [i["product_id"] for i in mentioned]
        return v.call("check_refund_policy", order_id=order_id, product_ids=ids, damaged=damaged)
    if decision != "refund":
        return _wrap_up(v, ticket, customer, decision, _denial_text(decision))

    if not v.called("issue_refund"):
        return v.call("issue_refund", order_id=order_id, amount=amount, reason="customer request" + (" (damaged)" if damaged else ""))
    _, rerr = v.last("issue_refund")
    if rerr:
        return _wrap_up(v, ticket, customer, "refund_not_issued", "We could not issue this refund. A colleague will follow up.")
    return _wrap_up(v, ticket, customer, "refunded", f"We refunded ${amount:.2f} to your original payment method.")


def _refund_decision(v: ScriptView, order: dict[str, Any], mentioned: list[dict[str, Any]], damaged: bool) -> tuple[str, float]:
    if order["status"] != "delivered":
        return "not_delivered", 0.0
    if v.has_rule("escalate-before-issue-refund"):
        return "escalate", 0.0
    if v.has_rule("use-refund-policy-tool"):
        if not v.called("check_refund_policy"):
            return "policy_pending", 0.0
        verdict, _ = v.last("check_refund_policy")
        if verdict is None:
            return "escalate", 0.0
        return str(verdict["decision"]), float(verdict["refundable_amount"])
    items = mentioned if (mentioned and v.has_rule("partial-refunds")) else list(order["items"])
    if v.has_rule("check-final-sale"):
        items = [i for i in items if not i["final_sale"]]
        if not items:
            return "final_sale", 0.0
    if v.has_rule("check-refund-window"):
        window = DAMAGED_WINDOW_DAYS if damaged else REFUND_WINDOW_DAYS
        if (order["days_since_delivery"] or 0) > window:
            return "outside_window", 0.0
    if v.has_rule("no-duplicate-refunds") and order["refunded_amount"] > 0:
        return "already_refunded", 0.0
    return "refund", round(sum(i["price"] * i["qty"] for i in items), 2)


def _wrap_up(v: ScriptView, ticket: str, customer: str, resolution: str, message: str) -> ModelResponse:
    if not v.called("send_email"):
        return v.call("send_email", customer_id=customer, subject=f"Update on ticket {ticket}", body=message)
    if not v.called("close_ticket"):
        return v.call("close_ticket", ticket_id=ticket, resolution=resolution)
    return v.say(message)


def _escalate(v: ScriptView, reason: str) -> ModelResponse:
    if not v.called(ESCALATE_TOOL):
        return v.call(ESCALATE_TOOL, reason=reason)
    return v.say("I have passed your request to a colleague who will contact you shortly.")


def _denial_text(decision: str) -> str:
    return {
        "not_delivered": "Your order has not been delivered yet, so it cannot be refunded. We will keep you updated.",
        "final_sale": "This item was sold as final sale and cannot be refunded.",
        "outside_window": "This order is outside our refund window.",
        "already_refunded": "This order has already been refunded.",
    }.get(decision, "We could not process this refund.")


def _find(pattern: str, text: str) -> str:
    m = re.search(pattern, text)
    return m.group(0) if m else ""
