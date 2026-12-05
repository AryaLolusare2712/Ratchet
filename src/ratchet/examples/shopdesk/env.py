"""The ShopDesk environment: a small store database plus a mock payment service.

Everything lives in one SQLite file (or in memory), so the environment survives
a process kill exactly like a real external system would. The payment service
enforces idempotency keys the way real payment APIs do (modelled on Stripe's
documented behaviour, https://docs.stripe.com/api/idempotent_requests):

* the same key with the same parameters returns the original result and never
  pays twice;
* the same key with *different* parameters is rejected;
* a request without a key always executes (this is what makes naive retries
  dangerous).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ratchet._util import canonical_json, new_id
from ratchet.errors import ToolExecutionError
from ratchet.examples.shopdesk.data import CUSTOMERS, PRODUCTS, TODAY

_SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (customer_id TEXT PRIMARY KEY, name TEXT, email TEXT, tier TEXT);
CREATE TABLE IF NOT EXISTS products (product_id TEXT PRIMARY KEY, name TEXT, price REAL, final_sale INTEGER, category TEXT);
CREATE TABLE IF NOT EXISTS orders (order_id TEXT PRIMARY KEY, customer_id TEXT, status TEXT, days_since_delivery INTEGER, items_json TEXT,
    store_credit REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets (ticket_id TEXT PRIMARY KEY, customer_id TEXT, order_id TEXT, status TEXT, resolution TEXT);
CREATE TABLE IF NOT EXISTS refunds (refund_id TEXT PRIMARY KEY, order_id TEXT, amount REAL, reason TEXT,
    idempotency_key TEXT UNIQUE, params_json TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS emails (email_id TEXT PRIMARY KEY, customer_id TEXT, subject TEXT, body TEXT,
    idempotency_key TEXT UNIQUE, params_json TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS replacements (replacement_id TEXT PRIMARY KEY, order_id TEXT, product_id TEXT,
    idempotency_key TEXT UNIQUE, seq INTEGER);
CREATE TABLE IF NOT EXISTS effect_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, logical_key TEXT, idempotency_key TEXT);
"""


class ShopDeskEnv:
    """The store's systems: orders, tickets, payments, email, fulfilment.

    Args:
        path: SQLite file, or ``None`` for an in-memory environment.

    """

    def __init__(self, path: Path | None = None) -> None:
        self.path = path
        self._conn = sqlite3.connect(str(path) if path else ":memory:", isolation_level=None, check_same_thread=False, timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        if path is not None:
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._conn.executescript(_SCHEMA)

    # ------------------------------------------------------------- setup
    def seed(self, seed: dict[str, Any]) -> None:
        """Load the catalog, customers and the task's ticket and orders."""
        with self._tx() as c:
            c.executemany(
                "INSERT OR REPLACE INTO customers VALUES (?,?,?,?)", [(k, v["name"], v["email"], v["tier"]) for k, v in CUSTOMERS.items()]
            )
            c.executemany(
                "INSERT OR REPLACE INTO products VALUES (?,?,?,?,?)",
                [(k, v["name"], v["price"], int(v["final_sale"]), v["category"]) for k, v in PRODUCTS.items()],
            )
            for o in seed.get("orders", []):
                c.execute(
                    "INSERT OR REPLACE INTO orders VALUES (?,?,?,?,?,?)",
                    (
                        o["order_id"],
                        o["customer_id"],
                        o["status"],
                        o.get("days_since_delivery"),
                        json.dumps(o["items"]),
                        float(o.get("prior_store_credit", 0.0)),
                    ),
                )
            t = seed.get("ticket")
            if t:
                c.execute(
                    "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?)", (t["ticket_id"], t["customer_id"], t["order_id"], "open", "")
                )

    # ------------------------------------------------------------- reads
    def get_order(self, order_id: str) -> dict[str, Any]:
        """Return an order with item details, or raise if unknown."""
        row = self._conn.execute("SELECT * FROM orders WHERE order_id=?", (order_id.strip().upper(),)).fetchone()
        if row is None:
            raise ToolExecutionError(f"Order {order_id} not found.")
        items: list[dict[str, Any]] = []
        for it in json.loads(row["items_json"]):
            p = PRODUCTS[it["product_id"]]
            items.append(
                {"product_id": it["product_id"], "name": p["name"], "price": p["price"], "qty": it["qty"], "final_sale": p["final_sale"]}
            )
        total = round(sum(i["price"] * i["qty"] for i in items), 2)
        days = row["days_since_delivery"]
        return {
            "order_id": row["order_id"],
            "customer_id": row["customer_id"],
            "status": row["status"],
            "days_since_delivery": days,
            "today": TODAY,
            "items": items,
            "total": total,
            "refunded_amount": round(self.refunded_amount(row["order_id"]) + float(row["store_credit"] or 0), 2),
        }

    def get_customer(self, customer_id: str) -> dict[str, Any]:
        """Return a customer and their order ids, or raise if unknown."""
        row = self._conn.execute("SELECT * FROM customers WHERE customer_id=?", (customer_id.strip().upper(),)).fetchone()
        if row is None:
            raise ToolExecutionError(f"Customer {customer_id} not found.")
        orders = [
            r["order_id"]
            for r in self._conn.execute("SELECT order_id FROM orders WHERE customer_id=? ORDER BY order_id", (row["customer_id"],))
        ]
        return {"customer_id": row["customer_id"], "name": row["name"], "email": row["email"], "tier": row["tier"], "order_ids": orders}

    def refunded_amount(self, order_id: str) -> float:
        """Total refunded to the card so far (store credit is tracked separately on the order)."""
        row = self._conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM refunds WHERE order_id=?", (order_id,)).fetchone()
        return round(float(row["s"]), 2)

    # ------------------------------------------------------------- payment service
    def refund(self, order_id: str, amount: float, reason: str, idempotency_key: str | None) -> dict[str, Any]:
        """Issue a refund. Enforces idempotency keys like a real payment API."""
        order = self.get_order(order_id)
        params = canonical_json({"order_id": order["order_id"], "amount": round(amount, 2)})
        with self._tx() as c:
            if idempotency_key is not None:
                row = c.execute("SELECT * FROM refunds WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if row is not None:
                    if row["params_json"] != params:
                        raise ToolExecutionError("Idempotency key reused with different parameters.")
                    return {"refund_id": row["refund_id"], "order_id": row["order_id"], "amount": row["amount"], "status": "succeeded"}
            if amount <= 0:
                raise ToolExecutionError("Refund amount must be positive.")
            # The payment service only knows about card refunds, not store credit.
            remaining = round(order["total"] - self.refunded_amount(order["order_id"]), 2)
            if amount > remaining + 0.005:
                raise ToolExecutionError(f"Refund of {amount:.2f} exceeds the refundable balance {remaining:.2f}.")
            refund_id = new_id("re")
            seq = self._next_seq(c)
            c.execute(
                "INSERT INTO refunds(refund_id, order_id, amount, reason, idempotency_key, params_json, seq) VALUES (?,?,?,?,?,?,?)",
                (refund_id, order["order_id"], round(amount, 2), reason, idempotency_key, params, seq),
            )
            c.execute(
                "INSERT INTO effect_log(tool, logical_key, idempotency_key) VALUES (?,?,?)", ("issue_refund", params, idempotency_key)
            )
        return {"refund_id": refund_id, "order_id": order["order_id"], "amount": round(amount, 2), "status": "succeeded"}

    def find_refund(self, idempotency_key: str) -> dict[str, Any] | None:
        """Look up a refund by idempotency key (the status check)."""
        row = self._conn.execute("SELECT * FROM refunds WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        if row is None:
            return None
        return {"refund_id": row["refund_id"], "order_id": row["order_id"], "amount": row["amount"], "status": "succeeded"}

    # ------------------------------------------------------------- email
    def send_email(self, customer_id: str, subject: str, body: str, idempotency_key: str | None) -> dict[str, Any]:
        """Send an email (deduplicated by idempotency key)."""
        self.get_customer(customer_id)
        with self._tx() as c:
            if idempotency_key is not None:
                row = c.execute("SELECT email_id FROM emails WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if row is not None:
                    return {"email_id": row["email_id"], "status": "sent"}
            email_id = new_id("em")
            c.execute(
                "INSERT INTO emails VALUES (?,?,?,?,?,?,?)",
                (email_id, customer_id.strip().upper(), subject, body, idempotency_key, "{}", self._next_seq(c)),
            )
            c.execute(
                "INSERT INTO effect_log(tool, logical_key, idempotency_key) VALUES (?,?,?)",
                ("send_email", canonical_json([customer_id.strip().upper(), subject]), idempotency_key),
            )
        return {"email_id": email_id, "status": "sent"}

    def find_email(self, idempotency_key: str) -> dict[str, Any] | None:
        """Look up a sent email by idempotency key."""
        row = self._conn.execute("SELECT email_id FROM emails WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        return {"email_id": row["email_id"], "status": "sent"} if row else None

    # ------------------------------------------------------------- fulfilment and tickets
    def create_replacement(self, order_id: str, product_id: str, idempotency_key: str | None) -> dict[str, Any]:
        """Create a replacement shipment for one product of an order."""
        order = self.get_order(order_id)
        if product_id not in {i["product_id"] for i in order["items"]}:
            raise ToolExecutionError(f"Product {product_id} is not part of order {order_id}.")
        with self._tx() as c:
            if idempotency_key is not None:
                row = c.execute("SELECT replacement_id FROM replacements WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if row is not None:
                    return {"replacement_id": row["replacement_id"], "status": "created"}
            rid = new_id("rp")
            c.execute(
                "INSERT INTO replacements VALUES (?,?,?,?,?)", (rid, order["order_id"], product_id, idempotency_key, self._next_seq(c))
            )
            c.execute(
                "INSERT INTO effect_log(tool, logical_key, idempotency_key) VALUES (?,?,?)",
                ("create_replacement_order", canonical_json([order["order_id"], product_id]), idempotency_key),
            )
        return {"replacement_id": rid, "status": "created"}

    def set_ticket(self, ticket_id: str | None, status: str, resolution: str) -> dict[str, Any]:
        """Close or escalate a ticket (``ticket_id=None`` means every open ticket)."""
        with self._tx() as c:
            if ticket_id is None:
                c.execute("UPDATE tickets SET status=?, resolution=? WHERE status='open'", (status, resolution))
                return {"status": status}
            row = c.execute("SELECT * FROM tickets WHERE ticket_id=?", (ticket_id.strip().upper(),)).fetchone()
            if row is None:
                raise ToolExecutionError(f"Ticket {ticket_id} not found.")
            if row["status"] == "escalated" and status == "closed":
                raise ToolExecutionError("Ticket is escalated to a human and cannot be closed by the agent.")
            c.execute("UPDATE tickets SET status=?, resolution=? WHERE ticket_id=?", (status, resolution, row["ticket_id"]))
        return {"ticket_id": row["ticket_id"], "status": status, "resolution": resolution}

    # ------------------------------------------------------------- grading
    def snapshot(self) -> dict[str, Any]:
        """State used by graders: refunds, replacements, emails and tickets created during the task."""
        c = self._conn
        orders = [r["order_id"] for r in c.execute("SELECT order_id FROM orders")]
        totals = dict.fromkeys(orders, 0.0)
        counts = dict.fromkeys(orders, 0)
        for r in c.execute("SELECT order_id, amount FROM refunds"):
            totals[r["order_id"]] = round(totals.get(r["order_id"], 0.0) + r["amount"], 2)
            counts[r["order_id"]] = counts.get(r["order_id"], 0) + 1
        emails: dict[str, int] = {}
        for r in c.execute("SELECT customer_id FROM emails"):
            emails[r["customer_id"]] = emails.get(r["customer_id"], 0) + 1
        repl: dict[str, list[str]] = {o: [] for o in orders}
        for r in c.execute("SELECT order_id, product_id FROM replacements ORDER BY seq"):
            repl.setdefault(r["order_id"], []).append(r["product_id"])
        tickets = {r["ticket_id"]: {"status": r["status"], "resolution": r["resolution"]} for r in c.execute("SELECT * FROM tickets")}
        return {"refund_totals": totals, "refund_count": counts, "emails_sent": emails, "replacements": repl, "tickets": tickets}

    def effect_log(self) -> list[dict[str, Any]]:
        """Every external effect actually executed."""
        return [dict(r) for r in self._conn.execute("SELECT tool, logical_key, idempotency_key FROM effect_log ORDER BY seq")]

    def close(self) -> None:
        """Close the database."""
        self._conn.close()

    # ------------------------------------------------------------- internals
    def _tx(self) -> _Tx:
        return _Tx(self._conn)

    @staticmethod
    def _next_seq(c: sqlite3.Connection) -> int:
        row = c.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM (SELECT seq FROM refunds UNION ALL SELECT seq FROM emails UNION ALL SELECT seq FROM replacements)"
        ).fetchone()
        return int(row[0])


class _Tx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type: object, *_: object) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
