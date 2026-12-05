"""ShopDesk: the main reference domain (e-commerce support with refunds).

Load it with ``ratchet --domain shopdesk ...`` or ``load_domain("shopdesk")``.
"""

from __future__ import annotations

from functools import cache
from importlib import resources
from pathlib import Path

from ratchet.domain import SimulatorHandler
from ratchet.evals.suite import Task, TaskSuite, load_suite
from ratchet.examples.shopdesk.env import ShopDeskEnv
from ratchet.examples.shopdesk.policy import REFUND_POLICY
from ratchet.examples.shopdesk.scripted import shopdesk_policy
from ratchet.examples.shopdesk.tools import build_tools, simulator_handlers
from ratchet.models.scripted import Script
from ratchet.spec.model import HarnessSpec, load_spec
from ratchet.tools.base import Tool

_PKG = resources.files(__name__)


class ShopDeskDomain:
    """The ShopDesk domain plug-in."""

    name = "shopdesk"
    policy_text = REFUND_POLICY

    def create_environment(self, task: Task, path: Path | None = None) -> ShopDeskEnv:
        """Fresh store seeded with the task's ticket and orders."""
        env = ShopDeskEnv(path)
        env.seed(task.seed)
        return env

    def open_environment(self, path: Path) -> ShopDeskEnv:
        """Re-open an existing store database."""
        return ShopDeskEnv(path)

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
        """The 64-task suite."""
        return _suite()

    def scripted_policy(self) -> Script:
        """Deterministic offline policy."""
        return shopdesk_policy


@cache
def _suite() -> TaskSuite:
    return load_suite(Path(str(_PKG.joinpath("suite.yaml"))))


domain = ShopDeskDomain()
"""The domain instance referenced as ``ratchet.examples.shopdesk:domain``."""

__all__ = ["ShopDeskDomain", "ShopDeskEnv", "domain"]
