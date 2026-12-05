"""ITDesk: the second reference domain (IT service desk).

It uses different tools and fails in different ways from ShopDesk, and it plugs
into Ratchet through the same :class:`~ratchet.domain.Domain` protocol with no
changes to the core. Load it with ``--domain itdesk`` or ``load_domain("itdesk")``.
"""

from __future__ import annotations

from functools import cache
from importlib import resources
from pathlib import Path

from ratchet.domain import SimulatorHandler
from ratchet.evals.suite import Task, TaskSuite, load_suite
from ratchet.examples.itdesk.env import ITDeskEnv
from ratchet.examples.itdesk.scripted import itdesk_policy
from ratchet.examples.itdesk.tools import build_tools, simulator_handlers
from ratchet.models.scripted import Script
from ratchet.spec.model import HarnessSpec, load_spec
from ratchet.tools.base import Tool

_PKG = resources.files(__name__)


class ITDeskDomain:
    """The ITDesk domain plug-in."""

    name = "itdesk"

    def create_environment(self, task: Task, path: Path | None = None) -> ITDeskEnv:
        """Fresh directory seeded with the task's users and ticket."""
        env = ITDeskEnv(path)
        env.seed(task.seed)
        return env

    def open_environment(self, path: Path) -> ITDeskEnv:
        """Re-open an existing directory database."""
        return ITDeskEnv(path)

    def tools(self) -> list[Tool]:
        """Real tools (they act on ``ctx.env``)."""
        return build_tools()

    def simulator(self) -> dict[str, SimulatorHandler]:
        """Replay simulator handlers."""
        return simulator_handlers()

    def default_spec(self) -> HarnessSpec:
        """The weak baseline spec."""
        return load_spec(Path(str(_PKG.joinpath("baseline_spec.yaml"))))

    def suite(self) -> TaskSuite:
        """The task suite."""
        return _suite()

    def scripted_policy(self) -> Script:
        """Deterministic offline policy."""
        return itdesk_policy


@cache
def _suite() -> TaskSuite:
    return load_suite(Path(str(_PKG.joinpath("suite.yaml"))))


domain = ITDeskDomain()
"""The domain instance referenced as ``ratchet.examples.itdesk:domain``."""

__all__ = ["ITDeskDomain", "ITDeskEnv", "domain"]
