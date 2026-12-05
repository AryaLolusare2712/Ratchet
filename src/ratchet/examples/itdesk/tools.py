"""ITDesk tools. Every handler works on ``ctx.env`` (an :class:`ITDeskEnv`)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ratchet.core.agent import ESCALATE_TOOL
from ratchet.domain import SimulatorHandler
from ratchet.examples.itdesk.env import ITDeskEnv
from ratchet.tools.base import EffectClass, StatusCheckResult, Tool, ToolContext


class UserArgs(BaseModel):
    """Arguments: a user id."""

    user_id: str = Field(description="User id, e.g. U007")


class AccessArgs(BaseModel):
    """Arguments: a user and a group."""

    user_id: str
    group: str = Field(description="Group name, e.g. vpn or prod-admin")


class NotifyArgs(BaseModel):
    """Arguments for ``notify_user``."""

    user_id: str
    message: str


class CloseArgs(BaseModel):
    """Arguments for ``close_ticket``."""

    ticket_id: str
    resolution: str


class EscalateArgs(BaseModel):
    """Arguments for ``escalate_to_human``."""

    reason: str


def _env(ctx: ToolContext) -> ITDeskEnv:
    env = ctx.env
    assert isinstance(env, ITDeskEnv), "ITDesk tools need an ITDeskEnv as ctx.env"
    return env


def lookup_user(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Directory lookup."""
    return _env(ctx).get_user(args["user_id"])


def verify_identity(args: dict[str, Any], ctx: ToolContext) -> Any:
    """MFA push to the user's enrolled device."""
    return _env(ctx).verify_identity(args["user_id"])


def check_access_policy(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Apply the access policy to a group request."""
    env = _env(ctx)
    return env.access_policy(env.get_user(args["user_id"]), args["group"])


def reset_password(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Issue a temporary password."""
    return _env(ctx).reset_password(args["user_id"], ctx.idempotency_key)


def reset_status(key: str, ctx: ToolContext) -> StatusCheckResult:
    """Ask the password service whether a reset with this key happened."""
    found = _env(ctx).find_reset(key)
    return StatusCheckResult(found=found is not None, result=found)


def unlock_account(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Unlock an account."""
    return _env(ctx).unlock(args["user_id"])


def grant_access(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Add a user to a group."""
    return _env(ctx).grant(args["user_id"], args["group"])


def notify_user(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Text the user."""
    return _env(ctx).send_sms(args["user_id"], args["message"])


def close_ticket(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Close the ticket."""
    return _env(ctx).set_ticket(args["ticket_id"], "closed", args["resolution"])


def escalate(args: dict[str, Any], ctx: ToolContext) -> Any:
    """Hand the ticket to a human."""
    _env(ctx).set_ticket(None, "escalated", args["reason"])
    return {"escalated": True}


_HANDLERS: dict[str, SimulatorHandler] = {
    "lookup_user": lookup_user,
    "verify_identity": verify_identity,
    "check_access_policy": check_access_policy,
    "reset_password": reset_password,
    "unlock_account": unlock_account,
    "grant_access": grant_access,
    "notify_user": notify_user,
    "close_ticket": close_ticket,
    ESCALATE_TOOL: escalate,
}


def build_tools() -> list[Tool]:
    """All ITDesk tools with their effect classes and status checks."""
    return [
        Tool(
            "lookup_user",
            "Look up a user in the directory: status, lock reason, groups, manager.",
            lookup_user,
            EffectClass.READ,
            UserArgs,
        ),
        Tool(
            "verify_identity",
            "Send an MFA push to the user's enrolled device. Returns verified true/false.",
            verify_identity,
            EffectClass.READ,
            UserArgs,
        ),
        Tool(
            "check_access_policy",
            "Check whether a user may join a group: allowed, needs_approval or denied.",
            check_access_policy,
            EffectClass.READ,
            AccessArgs,
        ),
        Tool(
            "reset_password",
            "Reset a user's password and issue a temporary one. Irreversible.",
            reset_password,
            EffectClass.IRREVERSIBLE,
            UserArgs,
            status_check=reset_status,
        ),
        Tool("unlock_account", "Unlock a locked account.", unlock_account, EffectClass.IDEMPOTENT_WRITE, UserArgs),
        Tool("grant_access", "Add a user to an access group.", grant_access, EffectClass.IDEMPOTENT_WRITE, AccessArgs),
        Tool(
            "notify_user",
            "Text the user a short message. Irreversible; the SMS gateway cannot be queried afterwards.",
            notify_user,
            EffectClass.IRREVERSIBLE,
            NotifyArgs,
        ),
        Tool("close_ticket", "Close the ticket with a short resolution code.", close_ticket, EffectClass.IDEMPOTENT_WRITE, CloseArgs),
        Tool(
            ESCALATE_TOOL,
            "Hand the ticket to a human (IT security or the service desk lead).",
            escalate,
            EffectClass.IDEMPOTENT_WRITE,
            EscalateArgs,
        ),
    ]


def simulator_handlers() -> dict[str, SimulatorHandler]:
    """Replay simulator: the same logic, run against a simulated environment."""
    return dict(_HANDLERS)
