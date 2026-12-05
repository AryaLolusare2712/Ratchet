"""Fault injection: crashes, timeouts, rate limits, 5xx errors, malformed output, slowness.

A :class:`FaultInjector` is handed to the agent runtime, which calls its hooks
at well-defined points of every step. Faults are:

* **seedable and reproducible**: whether a probabilistic fault fires is a pure
  function of the seed, the task, the step and the fault;
* **fire-once**: each fault is recorded in the journal before it takes effect,
  so a resumed run does not crash at the same point forever.

``crash`` faults really end the process with :func:`os._exit` (no cleanup, no
``finally`` blocks, exactly like ``kill -9``) when ``crash_mode="exit"``. Tests
that need to stay in one process use ``crash_mode="raise"``, which raises
:class:`SimulatedCrash` (a ``BaseException``, so normal error handling cannot
swallow it).
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ratchet._util import stable_fraction
from ratchet.errors import MalformedOutputError, ModelError, RateLimitError, ToolTimeoutError, TransientError
from ratchet.journal.store import JournalStore

CRASH_EXIT_CODE = 86
"""Exit code used by injected process crashes."""

FaultKind = Literal[
    "crash",
    "tool_timeout_before",
    "tool_timeout_after",
    "rate_limit",
    "server_error",
    "malformed_output",
    "slow",
    "model_error",
]

CrashPhase = Literal["before_model", "before_intent", "after_intent", "after_call", "after_result"]


class SimulatedCrash(BaseException):
    """Raised instead of exiting when ``crash_mode="raise"``."""


class FaultSpec(BaseModel):
    """One fault in a schedule.

    Attributes:
        id: Unique id within the schedule (used for fire-once bookkeeping).
        kind: What to inject.
        tool: Only for calls to this tool (``None`` = any tool).
        effect: Only for tools of this effect class (``read``, ``idempotent_write``,
            ``irreversible``); ``None`` = any.
        step: Only at this step number (``None`` = any step).
        probability: Chance of firing at each matching point (``1.0`` = always).
        phase: For crashes: where in the step to crash.
        delay_s: For ``slow``: how long to sleep.
        per_step: For crashes: fire once per matching step instead of once per
            run (e.g. crash after *every* irreversible call, each once).

    """

    model_config = ConfigDict(extra="forbid")

    id: str
    kind: FaultKind
    tool: str | None = None
    effect: str | None = None
    step: int | None = None
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    phase: CrashPhase = "after_call"
    delay_s: float = Field(default=0.05, ge=0.0, le=30.0)
    per_step: bool = False


class FaultSchedule(BaseModel):
    """A list of faults plus the seed that makes them reproducible."""

    model_config = ConfigDict(extra="forbid")

    name: str = "custom"
    seed: int = 0
    faults: list[FaultSpec] = Field(default_factory=list[FaultSpec])


class FaultInjector:
    """Applies a :class:`FaultSchedule` to a running agent.

    Args:
        schedule: Faults to inject.
        journal: Used to record fired faults so each fires at most once per run.
        crash_mode: ``exit`` really kills the process; ``raise`` raises :class:`SimulatedCrash`.
        sleep: Injected for tests.
        true_effects: Real effect class per tool name. Used for ``effect`` filters
            when the runtime under test has been given altered effect classes (the
            naive baseline treats every tool as a read).
        once_per: ``run`` (default) fires each fault at most once per run id.
            ``journal`` fires it at most once across every run in the journal, so a
            runtime that restarts a task under a *new* run id is not crashed again
            (used by the naive chaos baseline, one journal per task).

    """

    def __init__(
        self,
        schedule: FaultSchedule,
        journal: JournalStore,
        crash_mode: Literal["exit", "raise"] = "exit",
        sleep: Callable[[float], None] = time.sleep,
        true_effects: dict[str, str] | None = None,
        once_per: Literal["run", "journal"] = "run",
    ) -> None:
        self.schedule = schedule
        self.true_effects = true_effects or {}
        self.once_per = once_per
        self.journal = journal
        self.crash_mode = crash_mode
        self._sleep = sleep
        self.fired: list[str] = []

    # -- hooks called by the runtime -------------------------------------------
    def on_model(self, run_id: str, step: int, fault_key: str) -> None:
        """Called before a model call that is not yet in the journal."""
        for f in self._matching(run_id, step, None, None, fault_key):
            if f.kind == "crash" and f.phase == "before_model":
                self._crash(run_id, step, f)
            elif f.kind == "model_error":
                self._record(run_id, step, f)
                raise ModelError("Injected model error (chaos).")

    def on_tool(
        self, run_id: str, step: int, tool: str, phase: CrashPhase | Literal["before_call"], fault_key: str, effect: str | None = None
    ) -> None:
        """Called at each phase of a tool step."""
        effect = self.true_effects.get(tool, effect)
        for f in self._matching(run_id, step, tool, effect, fault_key):
            if f.kind == "crash":
                if f.phase == phase:
                    self._crash(run_id, step, f)
                continue
            if phase == "before_call":
                if f.kind == "tool_timeout_before":
                    self._record(run_id, step, f)
                    raise ToolTimeoutError(f"Injected timeout before calling '{tool}' (chaos).")
                if f.kind == "rate_limit":
                    self._record(run_id, step, f)
                    raise RateLimitError(f"Injected rate limit on '{tool}' (chaos).", retry_after_s=0.0)
                if f.kind == "server_error":
                    self._record(run_id, step, f)
                    raise TransientError(f"Injected HTTP 503 from '{tool}' (chaos).")
                if f.kind == "slow":
                    self._record(run_id, step, f)
                    self._sleep(f.delay_s)
            elif phase == "after_call":
                if f.kind == "tool_timeout_after":
                    self._record(run_id, step, f)
                    raise ToolTimeoutError(f"Injected timeout after '{tool}' ran (chaos): the effect happened but the response was lost.")
                if f.kind == "malformed_output":
                    self._record(run_id, step, f)
                    raise MalformedOutputError(f"Injected truncated output from '{tool}' (chaos).")

    # -- internals --------------------------------------------------------------
    def _matching(self, run_id: str, step: int, tool: str | None, effect: str | None, fault_key: str) -> list[FaultSpec]:
        out: list[FaultSpec] = []
        for f in self.schedule.faults:
            is_model_fault = f.kind == "model_error" or (f.kind == "crash" and f.phase == "before_model")
            if (tool is None) != is_model_fault:
                continue
            if f.tool is not None and f.tool != tool:
                continue
            if f.effect is not None and f.effect != effect:
                continue
            if f.step is not None and f.step != step:
                continue
            if f.probability < 1.0 and stable_fraction(self.schedule.seed, fault_key, step, f.id) >= f.probability:
                continue
            if self._already_fired(run_id, f, step):
                continue
            out.append(f)
        return out

    def _already_fired(self, run_id: str, f: FaultSpec, step: int) -> bool:
        """Crashes fire at most once per run (or per step with ``per_step``); other faults at most once per step."""
        run_ids = [r.run_id for r in self.journal.list_runs()] if self.once_per == "journal" else [run_id]
        events = [e for rid in run_ids for e in self.journal.events(rid)]
        return any(
            e.kind == "fault" and e.payload.get("fault_id") == f.id and ((f.kind == "crash" and not f.per_step) or e.step == step)
            for e in events
        )

    def _record(self, run_id: str, step: int, f: FaultSpec) -> None:
        self.journal.append(run_id, step, "fault", {"fault_id": f.id, "kind": f.kind, "phase": f.phase, "tool": f.tool})
        self.fired.append(f.id)

    def _crash(self, run_id: str, step: int, f: FaultSpec) -> None:
        self._record(run_id, step, f)
        if self.crash_mode == "exit":
            os._exit(CRASH_EXIT_CODE)
        raise SimulatedCrash(f"crash at step {step} ({f.phase})")
