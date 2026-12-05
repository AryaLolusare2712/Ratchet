"""Record-and-replay sandbox.

**Record.** Every live run is already journaled. :func:`recording_from_run`
extracts the tool calls and responses of a run (redacted) as a
:class:`Recording`, and :class:`RecordingStore` keeps them by task.

**Replay.** :func:`replay_tools` builds stand-in tools for a candidate harness.
When the candidate agent calls a tool:

1. if the same call (tool + redacted, normalised arguments) appears in the
   recording, the recorded response is returned (each recorded call is used
   at most once, in order);
2. otherwise, if the domain registered a simulator handler for the tool, the
   simulator answers from a simulated environment (counted as ``simulated``);
3. otherwise the replay stops and is marked ``diverged``. Diverged replays are
   reported separately and never counted as passes.

Side-effecting calls answered from the recording are also applied to the
simulated environment (when a simulator exists) so final-state graders see a
consistent state.

**Safety.** While a replay runs, :func:`~ratchet.tools.base.set_replay_active`
is set; any attempt to invoke a real :class:`~ratchet.tools.Tool` raises
:class:`~ratchet.errors.ReplaySafetyError`. Replay tools are separate
``sandboxed`` objects that hold no reference to real handlers or the live
environment. This is enforced in code and covered by tests.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from ratchet._util import canonical_json, normalise, now_iso
from ratchet.domain import SimulatorHandler
from ratchet.errors import ReplayDivergedError, ToolExecutionError
from ratchet.journal.store import JournalStore
from ratchet.observe.redact import NULL_REDACTOR, Redactor
from ratchet.storage import Database, register_schema
from ratchet.tools.base import Tool, ToolContext, reset_replay_active, set_replay_active

register_schema(
    "recordings",
    """
    CREATE TABLE IF NOT EXISTS recordings (
        suite TEXT NOT NULL,
        task_id TEXT NOT NULL,
        run_id TEXT NOT NULL,
        spec_version INTEGER NOT NULL,
        calls_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (suite, task_id)
    );
    """,
)


@dataclass(frozen=True)
class RecordedCall:
    """One recorded tool call and its response."""

    tool: str
    args: dict[str, Any]
    result: Any
    error: str = ""


@dataclass
class Recording:
    """All tool calls of one recorded run."""

    run_id: str
    calls: list[RecordedCall]


@dataclass
class ReplayStats:
    """What happened during one replay."""

    recorded_hits: int = 0
    simulated: int = 0
    diverged: bool = False
    divergence: str = ""
    unmatched_recorded: int = 0


def call_key(tool: str, args: dict[str, Any], redactor: Redactor) -> str:
    """Matching key for a call: tool name plus redacted, normalised arguments."""
    return canonical_json([tool, normalise(redactor.data(args))])


def recording_from_run(journal: JournalStore, run_id: str, redactor: Redactor = NULL_REDACTOR) -> Recording:
    """Extract a redacted recording of every tool call in a journaled run."""
    calls: list[RecordedCall] = []
    for e in journal.events(run_id):
        if e.kind != "tool_result":
            continue
        p = e.payload
        if str(p.get("policy", "allow")) not in ("allow", "require_approval"):
            continue  # denied calls never reached the target system
        calls.append(
            RecordedCall(
                tool=p["name"],
                args=redactor.data(p["args"]),
                result=redactor.data(p.get("result")),
                error=redactor.text(p.get("error", "")),
            )
        )
    return Recording(run_id=run_id, calls=calls)


class RecordingStore:
    """Stores one recording per (suite, task): the 'production trace' replays use."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, suite: str, task_id: str, spec_version: int, recording: Recording) -> None:
        """Save or replace the recording for a task."""
        calls = [c.__dict__ for c in recording.calls]
        self.db.execute(
            "INSERT OR REPLACE INTO recordings(suite, task_id, run_id, spec_version, calls_json, created_at) VALUES (?,?,?,?,?,?)",
            (suite, task_id, recording.run_id, spec_version, canonical_json(calls), now_iso()),
        )

    def get(self, suite: str, task_id: str) -> Recording | None:
        """Return the recording for a task, if any."""
        row = self.db.query_one("SELECT run_id, calls_json FROM recordings WHERE suite=? AND task_id=?", (suite, task_id))
        if row is None:
            return None
        return Recording(row["run_id"], [RecordedCall(**c) for c in json.loads(row["calls_json"])])

    def tasks(self, suite: str) -> list[str]:
        """Task ids that have recordings."""
        return [r["task_id"] for r in self.db.query("SELECT task_id FROM recordings WHERE suite=? ORDER BY task_id", (suite,))]


class _Replayer:
    def __init__(self, recording: Recording, simulator: dict[str, SimulatorHandler], sim_env: Any, redactor: Redactor) -> None:
        self.simulator = simulator
        self.sim_env = sim_env
        self.redactor = redactor
        self.stats = ReplayStats()
        self._pool: dict[str, list[RecordedCall]] = {}
        for c in recording.calls:
            self._pool.setdefault(call_key(c.tool, c.args, redactor), []).append(c)

    def answer(self, tool: Tool, args: dict[str, Any], ctx: ToolContext) -> Any:
        key = call_key(tool.name, args, self.redactor)
        queue = self._pool.get(key)
        sim = self.simulator.get(tool.name)
        sim_ctx = ToolContext(run_id=ctx.run_id, step=ctx.step, idempotency_key=ctx.idempotency_key, env=self.sim_env)
        if queue:
            rec = queue.pop(0)
            self.stats.recorded_hits += 1
            if tool.effect.has_side_effects and sim is not None and not rec.error:
                sim(args, sim_ctx)  # keep the simulated state consistent with the recording
            if rec.error:
                raise ToolExecutionError(rec.error)
            return rec.result
        if sim is not None:
            self.stats.simulated += 1
            return sim(args, sim_ctx)
        self.stats.diverged = True
        self.stats.divergence = f"call {tool.name}({canonical_json(args)}) is not in the recording and no simulator is registered"
        raise ReplayDivergedError(self.stats.divergence)

    def finish(self) -> ReplayStats:
        self.stats.unmatched_recorded = sum(len(q) for q in self._pool.values())
        return self.stats


def replay_tools(
    real_tools: list[Tool],
    recording: Recording,
    simulator: dict[str, SimulatorHandler],
    sim_env: Any,
    redactor: Redactor = NULL_REDACTOR,
) -> tuple[list[Tool], _Replayer]:
    """Build sandboxed stand-ins for ``real_tools``.

    Only names, descriptions, schemas, effect classes and validators are copied
    from the real tools. Handlers and status checks are replaced; the stand-ins
    cannot reach the real systems.
    """
    replayer = _Replayer(recording, simulator, sim_env, redactor)
    stand_ins: list[Tool] = []
    for t in real_tools:

        def handler(args: dict[str, Any], ctx: ToolContext, _t: Tool = t) -> Any:
            return replayer.answer(_t, args, ctx)

        stand_ins.append(
            Tool(
                name=t.name,
                description=t.description,
                handler=handler,
                effect=t.effect,
                args_model=t.args_model,
                parameters=t.parameters,
                status_check=None,
                idempotent_args=t.idempotent_args,
                sandboxed=True,
            )
        )
    return stand_ins, replayer


@contextmanager
def replay_guard() -> Generator[None]:
    """Mark the current context as a replay sandbox for the duration of the block."""
    token = set_replay_active(True)
    try:
        yield
    finally:
        reset_replay_active(token)


@dataclass
class ReplaySummary:
    """Aggregate replay statistics for a batch of replays."""

    replays: int = 0
    diverged: int = 0
    recorded_hits: int = 0
    simulated: int = 0
    divergences: list[str] = field(default_factory=list[str])

    def add(self, stats: ReplayStats) -> None:
        """Fold one replay's stats into the summary."""
        self.replays += 1
        self.recorded_hits += stats.recorded_hits
        self.simulated += stats.simulated
        if stats.diverged:
            self.diverged += 1
            self.divergences.append(stats.divergence)
