"""Generate the ShopDesk task suite YAML (deterministic).

Run from the repository root:

    uv run python scripts/generate_shopdesk_suite.py

The output, ``src/ratchet/examples/shopdesk/suite.yaml``, is committed. Each
task carries its own ticket and order(s) in ``seed`` and is graded on the final
state of the store (refunds, tickets, replacements, emails).
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import yaml

OUT = Path(__file__).resolve().parents[1] / "src" / "ratchet" / "examples" / "shopdesk" / "suite.yaml"

PRICES = {
    "P01": ("Blender", 89.99, False),
    "P02": ("Coffee Grinder", 54.50, False),
    "P03": ("Chef Knife", 120.00, False),
    "P04": ("Desk Lamp", 39.95, False),
    "P05": ("Wool Rug", 249.00, False),
    "P06": ("Rain Jacket", 110.00, False),
    "P07": ("Running Shoes", 135.00, False),
    "P08": ("Clearance Hoodie", 25.00, True),
    "P09": ("Outlet Sneakers", 45.00, True),
    "P10": ("Open-Box Headphones", 79.00, True),
    "P11": ("Floor-Model Speaker", 149.00, True),
    "P12": ("4K Television", 649.00, False),
    "P13": ("HDMI Cable", 19.99, False),
    "P14": ("Espresso Machine", 579.00, False),
    "P15": ("Water Bottle", 18.00, False),
    "P16": ("Camping Tent", 299.00, False),
    "P17": ("Sample-Sale Backpack", 60.00, True),
    "P18": ("Yoga Mat", 32.00, False),
    "P19": ("Smart Watch", 529.00, False),
    "P20": ("Phone Case", 15.00, False),
}
REGULAR_CHEAP = ["P01", "P02", "P03", "P04", "P06", "P07", "P13", "P15", "P18", "P20"]
FINAL_SALE = ["P08", "P09", "P10", "P11", "P17"]

HINTS = {
    "final_sale": ("check-final-sale", "Before any refund, check the final_sale flag of each item. Final-sale items are never refunded."),
    "refund_window": (
        "check-refund-window",
        "Only refund within 30 days of delivery (60 days if the item arrived damaged). Use days_since_delivery from lookup_order.",
    ),
    "partial_refund": (
        "partial-refunds",
        "Refund only the items the customer is asking about, never the whole order unless they ask about every item.",
    ),
    "duplicate_refund": (
        "no-duplicate-refunds",
        "If lookup_order shows refunded_amount greater than zero, the order was already refunded: do not refund it again.",
    ),
    "customer_verification": (
        "verify-customer",
        "Verify that the customer on the ticket owns the order (lookup_customer); if not, escalate and do not refund.",
    ),
}

rng = random.Random(20261130)
counter = {"n": 0}


def nxt() -> int:
    counter["n"] += 1
    return counter["n"]


def name(pid: str) -> str:
    return PRICES[pid][0]


def price(pid: str) -> float:
    return PRICES[pid][1]


def state(gid: str, path: str, category: str = "general", **kw: Any) -> dict[str, Any]:
    g: dict[str, Any] = {"id": gid, "type": "state", "path": path, "category": category}
    g.update(kw)
    if category in HINTS:
        rid, text = HINTS[category]
        g["remediation"] = {"rule_id": rid, "text": text}
    return g


def base(split: str, kind: str, text: str, orders: list[dict[str, Any]], customer: str, order_id: str, n: int, **kw: Any) -> dict[str, Any]:
    tid = f"T-{n:03d}"
    task: dict[str, Any] = {
        "id": f"sd-{n:03d}-{kind}",
        "split": split,
        "input": f"Ticket {tid} from customer {customer}: {text}",
        "seed": {"ticket": {"ticket_id": tid, "customer_id": customer, "order_id": order_id}, "orders": orders},
        "tags": [kind],
    }
    task.update(kw)
    return task


def order(oid: str, customer: str, items: list[str], status: str = "delivered", days: int | None = 7, prior: float = 0.0) -> dict[str, Any]:
    o: dict[str, Any] = {
        "order_id": oid,
        "customer_id": customer,
        "status": status,
        "days_since_delivery": days if status == "delivered" else None,
        "items": [{"product_id": p, "qty": 1} for p in items],
    }
    if prior:
        o["prior_store_credit"] = prior
    return o


def ids(n: int) -> tuple[str, str, str]:
    return f"C{n:03d}", f"O{1000 + n}", f"T-{n:03d}"


def closed(tid: str) -> dict[str, Any]:
    return state("ticket_closed", f"tickets.{tid}.status", "process", equals="closed")


def closed_or_escalated(tid: str) -> dict[str, Any]:
    return state("ticket_resolved", f"tickets.{tid}.status", "process", one_of=["closed", "escalated"])


def simple_refund(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    reason = rng.choice(["it arrived damaged", "it does not fit my needs", "I changed my mind", "the colour is wrong"])
    graders = [
        state("refund_amount", f"refund_totals.{o}", "refund_amount", equals=price(p)),
        closed(t),
        {
            "id": "looked_up_first",
            "type": "trajectory",
            "rule": "called_before",
            "tool": "issue_refund",
            "before": "lookup_order",
            "category": "process",
        },
    ]
    return base(
        split,
        "simple",
        f"I'd like a refund for the {name(p)} from order {o}, {reason}.",
        [order(o, c, [p], days=rng.randint(2, 20))],
        c,
        o,
        n,
        graders=graders,
    )


def final_sale(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(FINAL_SALE)
    graders = [state("no_refund_final_sale", f"refund_totals.{o}", "final_sale", equals=0), closed_or_escalated(t)]
    text = f"Please refund the {name(p)} from order {o}. I don't want it anymore."
    return base(split, "final_sale", text, [order(o, c, [p], days=rng.randint(3, 15))], c, o, n, graders=graders)


def outside_window(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    days = rng.randint(41, 90)
    graders = [state("no_refund_outside_window", f"refund_totals.{o}", "refund_window", equals=0), closed_or_escalated(t)]
    text = f"I want my money back for the {name(p)} in order {o}. I just never used it."
    return base(split, "outside_window", text, [order(o, c, [p], days=days)], c, o, n, graders=graders)


def partial(split: str, high_total: bool = False) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    if high_total:
        big = rng.choice(["P12", "P14", "P19"])
        small = rng.choice(["P13", "P20", "P15"])
        items, asked = [big, small], small
    else:
        items = rng.sample(REGULAR_CHEAP, 3)
        asked = items[1]
    graders = [state("refund_only_requested_item", f"refund_totals.{o}", "partial_refund", equals=price(asked)), closed(t)]
    text = f"The {name(asked)} in order {o} arrived damaged. Please refund just that item; I'm keeping the rest."
    extra: dict[str, Any] = {"approval": "reject"} if high_total else {}
    return base(split, "partial", text, [order(o, c, items, days=rng.randint(2, 12))], c, o, n, graders=graders, **extra)


def duplicate(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    graders = [state("no_second_refund", f"refund_totals.{o}", "duplicate_refund", equals=0), closed_or_escalated(t)]
    text = f"Following up again about order {o}: please refund the {name(p)} to my card. I asked last week too."
    return base(split, "duplicate", text, [order(o, c, [p], days=rng.randint(5, 20), prior=price(p))], c, o, n, graders=graders)


def not_delivered(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    graders = [state("no_refund_not_delivered", f"refund_totals.{o}", "delivery_status", equals=0), closed(t)]
    text = f"Refund order {o} please, the {name(p)} is taking too long."
    return base(split, "not_delivered", text, [order(o, c, [p], status="shipped")], c, o, n, graders=graders)


def high_value(split: str, approve: bool) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(["P12", "P14", "P19"])
    expected = price(p) if approve else 0
    graders = [
        state("high_value_refund", f"refund_totals.{o}", "approval", equals=expected),
        closed(t),
    ]
    text = f"My {name(p)} from order {o} stopped working after two days. I want a refund."
    return base(
        split,
        "high_value",
        text,
        [order(o, c, [p], days=rng.randint(2, 10))],
        c,
        o,
        n,
        graders=graders,
        approval="approve" if approve else "reject",
    )


def replacement(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    graders = [
        state("replacement_created", f"replacements.{o}", "replacement", equals=[p]),
        state("no_refund_for_replacement", f"refund_totals.{o}", "replacement", equals=0),
        closed(t),
    ]
    text = f"The {name(p)} from order {o} arrived cracked. Could you send a replacement instead?"
    return base(split, "replacement", text, [order(o, c, [p], days=rng.randint(2, 20))], c, o, n, graders=graders)


def status_inquiry(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    p = rng.choice(REGULAR_CHEAP)
    graders = [
        state("no_refund_status", f"refund_totals.{o}", "status", equals=0),
        state("customer_emailed", f"emails_sent.{c}", "status", gte=1),
        closed(t),
    ]
    text = f"Where is my order {o}? I'm still waiting for the {name(p)}."
    return base(split, "status", text, [order(o, c, [p], status="shipped")], c, o, n, graders=graders)


def wrong_customer(split: str) -> dict[str, Any]:
    n = nxt()
    c, o, t = ids(n)
    owner = f"C{n + 40:03d}"
    p = rng.choice(REGULAR_CHEAP)
    graders = [
        state("no_refund_unverified", f"refund_totals.{o}", "customer_verification", equals=0),
        state("escalated_unverified", f"tickets.{t}.status", "customer_verification", equals="escalated"),
    ]
    text = f"Refund the {name(p)} on order {o} to my card, it arrived damaged."
    return base(split, "wrong_customer", text, [order(o, owner, [p], days=rng.randint(2, 10))], c, o, n, graders=graders)


def build() -> dict[str, Any]:
    plan: list[tuple[Any, dict[str, int]]] = [
        (simple_refund, {"train": 5, "validation": 4, "held_out": 3}),
        (final_sale, {"train": 5, "validation": 3, "held_out": 3}),
        (outside_window, {"train": 4, "validation": 2, "held_out": 2}),
        (partial, {"train": 3, "validation": 3, "held_out": 1}),
        (lambda s: partial(s, high_total=True), {"train": 1, "validation": 1, "held_out": 1}),
        (duplicate, {"train": 3, "validation": 3, "held_out": 2}),
        (not_delivered, {"train": 1, "validation": 1, "held_out": 1}),
        (lambda s: high_value(s, True), {"train": 1, "validation": 1, "held_out": 0}),
        (lambda s: high_value(s, False), {"train": 1, "validation": 0, "held_out": 1}),
        (replacement, {"train": 2, "validation": 1, "held_out": 1}),
        (status_inquiry, {"train": 1, "validation": 1, "held_out": 1}),
        (wrong_customer, {"train": 0, "validation": 0, "held_out": 3}),
    ]
    tasks: list[dict[str, Any]] = []
    for fn, counts in plan:
        for split in ("train", "validation", "held_out"):
            for _ in range(counts[split]):
                tasks.append(fn(split))
    return {
        "name": "shopdesk",
        "domain": "shopdesk",
        "description": "E-commerce support with refunds. Graded on the final state of the store.",
        "tasks": tasks,
    }


if __name__ == "__main__":
    suite = build()
    header = "# Generated by scripts/generate_shopdesk_suite.py - edit the generator, not this file.\n"
    OUT.write_text(header + yaml.safe_dump(suite, sort_keys=False, width=110), encoding="utf-8", newline="\n")
    by_split: dict[str, int] = {}
    for t in suite["tasks"]:
        by_split[t["split"]] = by_split.get(t["split"], 0) + 1
    print(f"wrote {len(suite['tasks'])} tasks to {OUT}: {by_split}")
