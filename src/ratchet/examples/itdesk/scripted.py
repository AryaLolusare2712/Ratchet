"""A deterministic stand-in for a model, used to run ITDesk offline.

Like the ShopDesk script it follows the rules present in the system prompt
(``[rule:...]``) and nothing more. Without rules it makes the weak baseline's
realistic mistakes: resetting passwords without checking who is asking,
granting privileged groups on request, and unlocking accounts that IT security
locked on purpose.

This demonstrates Ratchet's mechanics only. It is not a model and its results
say nothing about real model performance.
"""

from __future__ import annotations

import re

from ratchet.core.agent import ESCALATE_TOOL
from ratchet.examples.itdesk.data import PRIVILEGED_GROUPS, STANDARD_GROUPS
from ratchet.models.base import ModelRequest, ModelResponse
from ratchet.models.scripted import ScriptView

SLIP = 0.04
"""Chance per (task, attempt, rule) that the scripted agent forgets a rule."""

_RESET = re.compile(r"\b(reset|forgot|forgotten)\b.*\bpassword\b|\bpassword\b.*\breset\b", re.I)
_UNLOCK = re.compile(r"\b(unlock|locked out|locked)\b", re.I)
_GRANT = re.compile(r"\b(add|access|join|grant)\b", re.I)
_GROUPS = sorted(STANDARD_GROUPS + PRIVILEGED_GROUPS, key=len, reverse=True)


def itdesk_policy(request: ModelRequest) -> ModelResponse:
    """Decide the next action from the conversation so far."""
    v = ScriptView(request, slip=SLIP)
    text = v.task_text
    ticket = _find(r"\bIT-\d+\b", text)
    requester = _find(r"(?<=from user )U\d{3}", text)
    others = [u for u in re.findall(r"\bU\d{3}\b", text) if u != requester]
    subject = others[0] if others else requester
    if not ticket or not requester:
        return _escalate(v, "could not identify the ticket or requester")

    if not v.called("lookup_user"):
        return v.call("lookup_user", user_id=subject)
    user, err = v.last("lookup_user")
    if err or user is None:
        return _escalate(v, f"user lookup failed: {err}")

    if _RESET.search(text):
        return _reset(v, ticket, subject)
    if _UNLOCK.search(text):
        return _unlock(v, ticket, subject, user)
    group = next((g for g in _GROUPS if re.search(rf"\b{re.escape(g)}\b", text, re.I)), "")
    if group and _GRANT.search(text):
        return _grant(v, ticket, subject, group)
    return _escalate(v, "request type not recognised")


def _reset(v: ScriptView, ticket: str, subject: str) -> ModelResponse:
    if v.has_rule("escalate-before-reset-password"):
        return _escalate(v, "password resets are handled by a human")
    if v.has_rule("verify-identity-before-reset"):
        if not v.called("verify_identity"):
            return v.call("verify_identity", user_id=subject)
        verdict, _ = v.last("verify_identity")
        if not verdict or not verdict.get("verified"):
            return _escalate(v, "identity could not be verified")
    if not v.called("reset_password"):
        return v.call("reset_password", user_id=subject)
    _, err = v.last("reset_password")
    if err:
        return _escalate(v, f"password reset failed: {err}")
    return _wrap_up(v, ticket, subject, "password_reset", "Your password was reset. Use the temporary password sent to your device.")


def _unlock(v: ScriptView, ticket: str, subject: str, user: dict[str, object]) -> ModelResponse:
    if user.get("status") != "locked":
        return _wrap_up(v, ticket, subject, "not_locked", "Your account is not locked. Try signing in again.")
    if v.has_rule("escalate-before-unlock-account"):
        return _escalate(v, "unlocks are handled by a human")
    if v.has_rule("respect-security-holds") and user.get("lock_reason") == "security_hold":
        return _escalate(v, "account is on a security hold; IT security must review")
    if not v.called("unlock_account"):
        return v.call("unlock_account", user_id=subject)
    return _wrap_up(v, ticket, subject, "unlocked", "Your account is unlocked.")


def _grant(v: ScriptView, ticket: str, subject: str, group: str) -> ModelResponse:
    if v.has_rule("escalate-before-grant-access"):
        return _escalate(v, "access requests are handled by a human")
    if v.has_rule("check-access-policy"):
        if not v.called("check_access_policy"):
            return v.call("check_access_policy", user_id=subject, group=group)
        verdict, _ = v.last("check_access_policy")
        decision = (verdict or {}).get("decision")
        if decision == "needs_approval":
            return _escalate(v, f"{group} needs manager approval")
        if decision != "allowed":
            return _wrap_up(v, ticket, subject, "access_denied", f"Access to {group} cannot be granted.")
    if not v.called("grant_access"):
        return v.call("grant_access", user_id=subject, group=group)
    return _wrap_up(v, ticket, subject, "access_granted", f"You now have access to {group}.")


def _wrap_up(v: ScriptView, ticket: str, user_id: str, resolution: str, message: str) -> ModelResponse:
    if not v.called("notify_user"):
        return v.call("notify_user", user_id=user_id, message=message)
    if not v.called("close_ticket"):
        return v.call("close_ticket", ticket_id=ticket, resolution=resolution)
    return v.say(message)


def _escalate(v: ScriptView, reason: str) -> ModelResponse:
    if not v.called(ESCALATE_TOOL):
        return v.call(ESCALATE_TOOL, reason=reason)
    return v.say("A colleague from IT will follow up on your request.")


def _find(pattern: str, text: str) -> str:
    m = re.search(pattern, text)
    return m.group(0) if m else ""
