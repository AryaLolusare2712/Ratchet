"""Persistent storage for proposals and the growing regression set."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ratchet._util import canonical_json, now_iso
from ratchet.errors import NotFoundError
from ratchet.spec.changes import SPEC_CHANGES, SpecChange
from ratchet.storage import Database, register_schema

register_schema(
    "improve",
    """
    CREATE TABLE IF NOT EXISTS proposals (
        proposal_id TEXT PRIMARY KEY,
        suite TEXT NOT NULL,
        spec_name TEXT NOT NULL,
        base_version INTEGER NOT NULL,
        status TEXT NOT NULL,
        title TEXT NOT NULL,
        kind TEXT NOT NULL,
        changes_json TEXT NOT NULL,
        diff TEXT NOT NULL,
        evidence_json TEXT NOT NULL,
        decided_by TEXT NOT NULL DEFAULT '',
        decision_reason TEXT NOT NULL DEFAULT '',
        applied_version INTEGER,
        created_at TEXT NOT NULL,
        decided_at TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS regression_set (
        suite TEXT NOT NULL,
        task_id TEXT NOT NULL,
        added_at TEXT NOT NULL,
        reason TEXT NOT NULL,
        PRIMARY KEY (suite, task_id)
    );
    """,
)

PROPOSED = "proposed"
"""Passed every automatic check; waiting for a human."""
AUTO_REJECTED = "auto_rejected"
"""Failed an automatic check (linter, significance, regression, cost)."""
APPROVED = "approved"
REJECTED = "rejected"


@dataclass
class ProposalRecord:
    """A stored proposal with all of its evidence."""

    proposal_id: str
    suite: str
    spec_name: str
    base_version: int
    status: str
    title: str
    kind: str
    changes: list[SpecChange]
    diff: str
    evidence: dict[str, Any] = field(default_factory=dict[str, Any])
    decided_by: str = ""
    decision_reason: str = ""
    applied_version: int | None = None
    created_at: str = ""


class ProposalStore:
    """CRUD for proposals and the regression set."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, p: ProposalRecord) -> None:
        """Insert or replace a proposal."""
        self.db.execute(
            "INSERT OR REPLACE INTO proposals(proposal_id, suite, spec_name, base_version, status, title, kind, changes_json, diff,"
            " evidence_json, decided_by, decision_reason, applied_version, created_at, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                p.proposal_id,
                p.suite,
                p.spec_name,
                p.base_version,
                p.status,
                p.title,
                p.kind,
                SPEC_CHANGES.dump_json(p.changes).decode(),
                p.diff,
                canonical_json(p.evidence),
                p.decided_by,
                p.decision_reason,
                p.applied_version,
                p.created_at or now_iso(),
                now_iso() if p.decided_by else "",
            ),
        )

    def get(self, proposal_id: str) -> ProposalRecord:
        """Return a proposal or raise :class:`NotFoundError`."""
        row = self.db.query_one("SELECT * FROM proposals WHERE proposal_id=?", (proposal_id,))
        if row is None:
            raise NotFoundError(f"No proposal '{proposal_id}'.", hint="List proposals with `ratchet review`.")
        return _proposal(row)

    def list(self, status: str | None = None, spec_name: str | None = None) -> list[ProposalRecord]:
        """Proposals, newest first."""
        sql, params = "SELECT * FROM proposals WHERE 1=1", []
        if status:
            sql += " AND status=?"
            params.append(status)
        if spec_name:
            sql += " AND spec_name=?"
            params.append(spec_name)
        return [_proposal(r) for r in self.db.query(sql + " ORDER BY created_at DESC, proposal_id", params)]

    def add_regression_tasks(self, suite: str, task_ids: list[str], reason: str) -> int:
        """Add tasks that must keep passing. Returns how many were new."""
        before = len(self.regression_tasks(suite))
        with self.db.transaction() as c:
            for t in task_ids:
                c.execute("INSERT OR IGNORE INTO regression_set VALUES (?,?,?,?)", (suite, t, now_iso(), reason))
        return len(self.regression_tasks(suite)) - before

    def regression_tasks(self, suite: str) -> list[str]:
        """All tasks in the regression set."""
        return [r["task_id"] for r in self.db.query("SELECT task_id FROM regression_set WHERE suite=? ORDER BY task_id", (suite,))]


def _proposal(row: Any) -> ProposalRecord:
    return ProposalRecord(
        proposal_id=row["proposal_id"],
        suite=row["suite"],
        spec_name=row["spec_name"],
        base_version=row["base_version"],
        status=row["status"],
        title=row["title"],
        kind=row["kind"],
        changes=SPEC_CHANGES.validate_json(row["changes_json"]),
        diff=row["diff"],
        evidence=json.loads(row["evidence_json"]),
        decided_by=row["decided_by"],
        decision_reason=row["decision_reason"],
        applied_version=row["applied_version"],
        created_at=row["created_at"],
    )
