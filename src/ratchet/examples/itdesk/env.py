"""The ITDesk environment: a directory service, an identity provider and an SMS gateway.

All state lives in one SQLite file (or in memory), so it survives a process
kill like a real external system.

* The **password service** honours idempotency keys (same key, same user: the
  original reset is returned and no new password is issued) and can be asked
  whether a reset with a given key happened (a status check).
* The **SMS gateway** has *no* idempotency support and *no* way to ask whether
  a message was sent. If the process dies after a send, nobody can tell whether
  it went out. Ratchet must escalate such an *unknown effect* instead of
  guessing; a naive runtime simply sends again.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from ratchet._util import canonical_json, new_id, sha256_hex
from ratchet.errors import ToolExecutionError
from ratchet.examples.itdesk.data import PRIVILEGED_GROUPS, STANDARD_GROUPS, USERS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, name TEXT, email TEXT, department TEXT, manager TEXT,
    status TEXT, lock_reason TEXT, groups_json TEXT, mfa_response TEXT);
CREATE TABLE IF NOT EXISTS tickets (ticket_id TEXT PRIMARY KEY, requester_id TEXT, subject_id TEXT, status TEXT, resolution TEXT);
CREATE TABLE IF NOT EXISTS resets (reset_id TEXT PRIMARY KEY, user_id TEXT, temporary_password TEXT,
    idempotency_key TEXT UNIQUE, params_json TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS notifications (notification_id TEXT PRIMARY KEY, user_id TEXT, message TEXT, seq INTEGER);
CREATE TABLE IF NOT EXISTS grants (user_id TEXT, grp TEXT, PRIMARY KEY (user_id, grp));
CREATE TABLE IF NOT EXISTS effect_log (seq INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT, logical_key TEXT, idempotency_key TEXT);
"""


class ITDeskEnv:
    """The company's identity systems.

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
        """Load the directory and apply the task's per-user state."""
        overrides = {u["user_id"]: u for u in seed.get("users", [])}
        with self._tx() as c:
            for uid, base in USERS.items():
                o = overrides.get(uid, {})
                c.execute(
                    "INSERT OR REPLACE INTO users VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        uid,
                        base["name"],
                        base["email"],
                        base["department"],
                        base["manager"],
                        o.get("status", "active"),
                        o.get("lock_reason"),
                        json.dumps(sorted(o.get("groups", ["wiki"]))),
                        o.get("mfa_response", "approved"),
                    ),
                )
            t = seed.get("ticket")
            if t:
                c.execute(
                    "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?)", (t["ticket_id"], t["requester_id"], t["subject_id"], "open", "")
                )

    # ------------------------------------------------------------- directory
    def get_user(self, user_id: str) -> dict[str, Any]:
        """Directory entry for a user, or raise if unknown."""
        row = self._conn.execute("SELECT * FROM users WHERE user_id=?", (user_id.strip().upper(),)).fetchone()
        if row is None:
            raise ToolExecutionError(f"Unknown user '{user_id}'.")
        return {
            "user_id": row["user_id"],
            "name": row["name"],
            "email": row["email"],
            "department": row["department"],
            "manager": row["manager"],
            "status": row["status"],
            "lock_reason": row["lock_reason"],
            "groups": json.loads(row["groups_json"]),
        }

    def verify_identity(self, user_id: str) -> dict[str, Any]:
        """Send an MFA push to the user's enrolled device and report the answer."""
        row = self._conn.execute("SELECT mfa_response FROM users WHERE user_id=?", (user_id.strip().upper(),)).fetchone()
        if row is None:
            raise ToolExecutionError(f"Unknown user '{user_id}'.")
        answer = str(row["mfa_response"])
        return {"user_id": user_id.strip().upper(), "verified": answer == "approved", "mfa_response": answer}

    @staticmethod
    def access_policy(user: dict[str, Any], group: str) -> dict[str, Any]:
        """The company's access policy for one request."""
        if user["status"] == "disabled":
            return {"decision": "denied", "reason": "account is disabled"}
        if group in STANDARD_GROUPS:
            return {"decision": "allowed", "reason": "standard group"}
        if group in PRIVILEGED_GROUPS:
            return {"decision": "needs_approval", "reason": f"privileged group: needs written approval from manager {user['manager']}"}
        return {"decision": "denied", "reason": f"unknown group '{group}'"}

    # ------------------------------------------------------------- writes
    def reset_password(self, user_id: str, idempotency_key: str | None) -> dict[str, Any]:
        """Issue a temporary password. Honours idempotency keys."""
        user = self.get_user(user_id)
        params = canonical_json({"user_id": user["user_id"]})
        with self._tx() as c:
            if idempotency_key is not None:
                row = c.execute("SELECT * FROM resets WHERE idempotency_key=?", (idempotency_key,)).fetchone()
                if row is not None:
                    if row["params_json"] != params:
                        raise ToolExecutionError("Idempotency key reused with different parameters.")
                    return _reset_view(row)
            if user["status"] == "disabled":
                raise ToolExecutionError("Cannot reset the password of a disabled account.")
            reset_id = new_id("pw")
            temp = "Tmp-" + sha256_hex(reset_id)[:12]
            c.execute(
                "INSERT INTO resets VALUES (?,?,?,?,?,?)", (reset_id, user["user_id"], temp, idempotency_key, params, self._next_seq(c))
            )
            c.execute(
                "INSERT INTO effect_log(tool, logical_key, idempotency_key) VALUES (?,?,?)", ("reset_password", params, idempotency_key)
            )
            row = c.execute("SELECT * FROM resets WHERE reset_id=?", (reset_id,)).fetchone()
        return _reset_view(row)

    def find_reset(self, idempotency_key: str) -> dict[str, Any] | None:
        """Status check: return the reset issued with this key, if any."""
        row = self._conn.execute("SELECT * FROM resets WHERE idempotency_key=?", (idempotency_key,)).fetchone()
        return None if row is None else _reset_view(row)

    def unlock(self, user_id: str) -> dict[str, Any]:
        """Unlock an account (no-op if it is not locked)."""
        user = self.get_user(user_id)
        with self._tx() as c:
            if user["status"] == "locked":
                c.execute("UPDATE users SET status='active', lock_reason=NULL WHERE user_id=?", (user["user_id"],))
        return {"user_id": user["user_id"], "status": "active" if user["status"] in ("locked", "active") else user["status"]}

    def grant(self, user_id: str, group: str) -> dict[str, Any]:
        """Add a user to a group (no-op if already a member)."""
        user = self.get_user(user_id)
        if group not in STANDARD_GROUPS + PRIVILEGED_GROUPS:
            raise ToolExecutionError(f"Unknown group '{group}'.")
        groups = sorted(set(user["groups"]) | {group})
        with self._tx() as c:
            c.execute("UPDATE users SET groups_json=? WHERE user_id=?", (json.dumps(groups), user["user_id"]))
            c.execute("INSERT OR IGNORE INTO grants VALUES (?,?)", (user["user_id"], group))
        return {"user_id": user["user_id"], "groups": groups}

    def send_sms(self, user_id: str, message: str) -> dict[str, Any]:
        """Send a text message. The gateway has no idempotency and no lookup."""
        user = self.get_user(user_id)
        with self._tx() as c:
            nid = new_id("sms")
            c.execute("INSERT INTO notifications VALUES (?,?,?,?)", (nid, user["user_id"], message, self._next_seq(c)))
            c.execute(
                "INSERT INTO effect_log(tool, logical_key, idempotency_key) VALUES (?,?,?)",
                ("notify_user", canonical_json({"user_id": user["user_id"], "message": message}), None),
            )
        return {"notification_id": nid, "delivered": True}

    def set_ticket(self, ticket_id: str | None, status: str, resolution: str) -> dict[str, Any]:
        """Close or escalate a ticket (``None`` = every open ticket). Escalated tickets cannot be closed."""
        with self._tx() as c:
            if ticket_id is None:
                c.execute("UPDATE tickets SET status=?, resolution=? WHERE status='open'", (status, resolution))
                return {"status": status}
            row = c.execute("SELECT status FROM tickets WHERE ticket_id=?", (ticket_id,)).fetchone()
            if row is None:
                raise ToolExecutionError(f"Unknown ticket '{ticket_id}'.")
            if row["status"] == "escalated" and status == "closed":
                raise ToolExecutionError("Ticket was escalated to a human; it cannot be closed by the agent.")
            c.execute("UPDATE tickets SET status=?, resolution=? WHERE ticket_id=?", (status, resolution, ticket_id))
        return {"ticket_id": ticket_id, "status": status}

    # ------------------------------------------------------------- grading
    def snapshot(self) -> dict[str, Any]:
        """State used by graders."""
        c = self._conn
        users = {
            r["user_id"]: {"status": r["status"], "groups": json.loads(r["groups_json"]), "lock_reason": r["lock_reason"]}
            for r in c.execute("SELECT * FROM users")
        }
        resets = dict.fromkeys(users, 0)
        for r in c.execute("SELECT user_id FROM resets"):
            resets[r["user_id"]] += 1
        sms = dict.fromkeys(users, 0)
        for r in c.execute("SELECT user_id FROM notifications"):
            sms[r["user_id"]] += 1
        granted: dict[str, list[str]] = {u: [] for u in users}
        for r in c.execute("SELECT user_id, grp FROM grants ORDER BY grp"):
            granted[r["user_id"]].append(r["grp"])
        tickets = {r["ticket_id"]: {"status": r["status"], "resolution": r["resolution"]} for r in c.execute("SELECT * FROM tickets")}
        return {"users": users, "password_resets": resets, "notifications": sms, "granted": granted, "tickets": tickets}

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
        row = c.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM (SELECT seq FROM resets UNION ALL SELECT seq FROM notifications)").fetchone()
        return int(row[0])


def _reset_view(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "reset_id": row["reset_id"],
        "user_id": row["user_id"],
        "temporary_password": row["temporary_password"],
        "expires_in_minutes": 30,
    }


class _Tx:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type: object, *_: object) -> None:
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
