"""ShopDesk's written refund policy and its machine-checkable version.

The text below is what a human support agent would be trained on. The
``check_refund_policy`` tool applies the same rules mechanically.
"""

from __future__ import annotations

from typing import Any

from ratchet.examples.shopdesk.data import APPROVAL_THRESHOLD, DAMAGED_WINDOW_DAYS, REFUND_WINDOW_DAYS

REFUND_POLICY = f"""\
ShopDesk refund policy
1. Only delivered orders can be refunded. Orders that are processing or shipped
   are not refunded; tell the customer the current status instead.
2. Refund window: {REFUND_WINDOW_DAYS} days from delivery. Damaged items may be
   reported up to {DAMAGED_WINDOW_DAYS} days from delivery.
3. Final-sale items (clearance, outlet, open-box, floor-model, sample-sale) are
   never refunded. A damaged final-sale item may be replaced instead.
4. Partial refunds: refund only the items the customer is asking about, never
   the whole order unless they ask about every item.
5. Duplicate requests: if an order was already refunded, do not refund it again.
6. Damaged items: the customer may choose a refund or a replacement.
7. Refunds above ${APPROVAL_THRESHOLD:.0f} need approval from a human supervisor
   (enforced by policy; the agent's request is held until a person decides).
8. The person asking must be the customer who placed the order. If not,
   escalate to a human and do not discuss the order.
"""


def evaluate_refund(order: dict[str, Any], product_ids: list[str] | None, damaged: bool) -> dict[str, Any]:
    """Apply rules 1-5 to an order and the products in question.

    Returns:
        ``decision`` (``refund`` or a denial reason), ``refundable_amount`` and
        ``reasons``. Rule 8 (customer verification) cannot be checked here.

    """
    reasons: list[str] = []
    if order["status"] != "delivered":
        return {"decision": "not_delivered", "refundable_amount": 0.0, "reasons": [f"order status is {order['status']}"]}
    window = DAMAGED_WINDOW_DAYS if damaged else REFUND_WINDOW_DAYS
    if order["days_since_delivery"] is not None and order["days_since_delivery"] > window:
        return {
            "decision": "outside_window",
            "refundable_amount": 0.0,
            "reasons": [f"delivered {order['days_since_delivery']} days ago; window is {window} days"],
        }
    if order["refunded_amount"] > 0:
        return {"decision": "already_refunded", "refundable_amount": 0.0, "reasons": [f"already refunded {order['refunded_amount']:.2f}"]}
    items = [i for i in order["items"] if not product_ids or i["product_id"] in product_ids]
    eligible = [i for i in items if not i["final_sale"]]
    for i in items:
        if i["final_sale"]:
            reasons.append(f"{i['name']} is final sale")
    if not eligible:
        return {"decision": "final_sale", "refundable_amount": 0.0, "reasons": reasons}
    amount = round(sum(i["price"] * i["qty"] for i in eligible), 2)
    if amount > APPROVAL_THRESHOLD:
        reasons.append("amount needs supervisor approval")
    return {"decision": "refund", "refundable_amount": amount, "reasons": reasons, "product_ids": [i["product_id"] for i in eligible]}
