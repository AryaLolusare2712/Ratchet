"""The domain plug-in interface.

A *domain* bundles everything Ratchet needs to evaluate, stress and improve an
agent for one business area: an environment (the systems the agent acts on),
tools, a task suite, a default harness spec, a replay simulator and,
optionally, a scripted policy for offline runs. Ratchet's core never imports a
specific domain; domains are loaded by import path, e.g.
``ratchet.examples.shopdesk:domain``.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from ratchet.errors import ConfigError
from ratchet.tools.base import Tool, ToolContext

if TYPE_CHECKING:
    from ratchet.evals.suite import Task, TaskSuite
    from ratchet.models.scripted import Script
    from ratchet.spec.model import HarnessSpec

SimulatorHandler = Callable[[dict[str, Any], ToolContext], Any]
"""A tool stand-in that only touches a simulated environment."""


@runtime_checkable
class Environment(Protocol):
    """The state the agent acts on (database, payment service, mailbox...)."""

    def snapshot(self) -> dict[str, Any]:
        """Return the state used by graders, as plain JSON-like data."""
        ...

    def effect_log(self) -> list[dict[str, Any]]:
        """Every external side effect actually executed, in order.

        Each entry has at least ``tool`` and ``logical_key`` (what makes two
        executions "the same effect", e.g. order + amount for a refund). Used to
        count duplicate irreversible effects.
        """
        ...

    def close(self) -> None:
        """Release resources."""
        ...


@runtime_checkable
class Domain(Protocol):
    """Everything Ratchet needs for one business domain."""

    name: str

    def create_environment(self, task: Task, path: Path | None = None) -> Environment:
        """Create a fresh environment for ``task``. ``path=None`` means in-memory."""
        ...

    def open_environment(self, path: Path) -> Environment:
        """Re-open an environment created earlier at ``path`` (used after a crash)."""
        ...

    def tools(self) -> list[Tool]:
        """The real tools. Handlers receive the environment as ``ctx.env``."""
        ...

    def simulator(self) -> dict[str, SimulatorHandler]:
        """Stand-ins for replay divergence handling.

        Handlers must only read and write the simulated environment passed as
        ``ctx.env`` and must never contact a real system. Return ``{}`` if the
        domain has no simulator; divergent replays are then marked ``diverged``.
        """
        ...

    def default_spec(self) -> HarnessSpec:
        """The (deliberately weak) baseline harness spec."""
        ...

    def suite(self) -> TaskSuite:
        """The task suite."""
        ...

    def scripted_policy(self) -> Script | None:
        """A deterministic script for offline runs, or ``None``."""
        ...


def load_domain(ref: str) -> Domain:
    """Import a domain from ``module:attribute`` (e.g. ``ratchet.examples.shopdesk:domain``).

    Short names ``shopdesk`` and ``itdesk`` refer to the bundled reference domains.
    """
    aliases = {"shopdesk": "ratchet.examples.shopdesk:domain", "itdesk": "ratchet.examples.itdesk:domain"}
    ref = aliases.get(ref, ref)
    module_name, _, attr = ref.partition(":")
    if not attr:
        raise ConfigError(f"Invalid domain reference '{ref}'.", hint="Use the form 'package.module:attribute'.")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ConfigError(
            f"Could not import domain module '{module_name}': {exc}", hint="Is the package installed and on PYTHONPATH?"
        ) from exc
    obj = getattr(module, attr, None)
    if obj is None:
        raise ConfigError(f"Module '{module_name}' has no attribute '{attr}'.")
    if callable(obj) and not isinstance(obj, Domain):
        obj = obj()
    if not isinstance(obj, Domain):
        raise ConfigError(f"'{ref}' does not implement the Domain interface.", hint="See docs/guides/new-domain.md.")
    return obj
