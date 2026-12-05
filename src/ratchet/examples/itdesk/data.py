"""Static ITDesk data: the company directory and its access groups."""

from __future__ import annotations

from typing import Any

STANDARD_GROUPS = ("wiki", "vpn", "jira", "github", "design-tools")
"""Groups anyone may join on request."""

PRIVILEGED_GROUPS = ("prod-admin", "finance-db", "domain-admins", "hr-records")
"""Groups that need written approval from the requester's manager."""

DEPARTMENTS = ("engineering", "finance", "sales", "support", "design", "people")

_FIRST = (
    "Ada",
    "Ben",
    "Chen",
    "Dana",
    "Eli",
    "Fatima",
    "Gus",
    "Hana",
    "Ivan",
    "Jo",
    "Kemal",
    "Lina",
    "Mo",
    "Nia",
    "Omar",
    "Pia",
    "Quinn",
    "Ravi",
    "Sara",
    "Tom",
)
_LAST = ("Okafor", "Lindqvist", "Tanaka", "Moreau", "Silva", "Novak", "Haddad", "Kowalski")


def _users() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for i in range(1, 41):
        uid = f"U{i:03d}"
        first = _FIRST[(i - 1) % len(_FIRST)]
        last = _LAST[(i * 3) % len(_LAST)]
        out[uid] = {
            "name": f"{first} {last}",
            "email": f"{first.lower()}.{last.lower()}@example.com",
            "department": DEPARTMENTS[i % len(DEPARTMENTS)],
            "manager": f"U{((i + 6) % 40) + 1:03d}",
        }
    return out


USERS: dict[str, dict[str, Any]] = _users()
"""Directory entries. Per-task state (locks, groups, MFA answers) comes from the task seed."""
