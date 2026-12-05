"""The tool interface: name, description, argument schema, effect class and handler."""

from __future__ import annotations

import contextvars
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from ratchet._util import canonical_json, normalise, sha256_hex
from ratchet.errors import ReplaySafetyError, ToolArgumentError


class EffectClass(StrEnum):
    """How dangerous it is to run a tool more than once.

    * ``read``: no side effects; always safe to repeat.
    * ``idempotent_write``: changes state, but repeating with the same
      idempotency key has no extra effect.
    * ``irreversible``: must never run twice (money moves, emails go out).
    """

    READ = "read"
    IDEMPOTENT_WRITE = "idempotent_write"
    IRREVERSIBLE = "irreversible"

    @property
    def has_side_effects(self) -> bool:
        """True for every class except ``read``."""
        return self is not EffectClass.READ


class EffectStatus(StrEnum):
    """Status of a side effect in the effect ledger."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class StatusCheckResult:
    """What a target system says about an effect, looked up by idempotency key.

    Attributes:
        found: True if the target system has a record of the effect.
        result: The original result of the effect, when ``found`` is True.

    """

    found: bool
    result: Any = None


@dataclass(frozen=True)
class ToolContext:
    """Information passed to every tool handler.

    Attributes:
        run_id: The current run.
        step: The step number of this call inside the run.
        idempotency_key: Deterministic key to pass to the target system. Set for
            every tool with side effects, ``None`` for reads.
        env: Domain-specific environment object (for example a database handle).

    """

    run_id: str
    step: int
    idempotency_key: str | None
    env: Any = None


class ToolHandler(Protocol):
    """Callable that performs the tool's action."""

    def __call__(self, args: dict[str, Any], ctx: ToolContext) -> Any:  # pragma: no cover - protocol
        """Run the tool and return a JSON-serialisable result."""
        ...


StatusCheck = Callable[[str, ToolContext], StatusCheckResult]
"""Looks up an effect in the target system by idempotency key."""

_REPLAY_ACTIVE: contextvars.ContextVar[bool] = contextvars.ContextVar("ratchet_replay_active", default=False)


def replay_active() -> bool:
    """Return True while a replay sandbox is running in the current context."""
    return _REPLAY_ACTIVE.get()


def set_replay_active(active: bool) -> contextvars.Token[bool]:
    """Mark the current context as inside (or outside) a replay sandbox."""
    return _REPLAY_ACTIVE.set(active)


def reset_replay_active(token: contextvars.Token[bool]) -> None:
    """Restore the replay flag saved by :func:`set_replay_active`."""
    _REPLAY_ACTIVE.reset(token)


@dataclass
class Tool:
    """A tool the agent can call.

    Attributes:
        name: Unique tool name shown to the model.
        description: What the tool does, shown to the model. A harness spec may
            override it.
        handler: Function that performs the action.
        effect: Effect class. Defaults to the safest assumption, ``irreversible``.
        args_model: Optional pydantic model used to validate arguments and to
            derive ``parameters``.
        parameters: JSON schema for the arguments. Derived from ``args_model``
            when not given.
        status_check: Optional lookup of an effect by idempotency key, used to
            reconcile effects left in ``unknown`` state by a crash.
        idempotent_args: Argument names that identify the logical effect. When
            set, only these are used to build the idempotency key; otherwise all
            arguments are used.

    """

    name: str
    description: str
    handler: ToolHandler
    effect: EffectClass = EffectClass.IRREVERSIBLE
    args_model: type[BaseModel] | None = None
    parameters: dict[str, Any] = field(default_factory=dict[str, Any])
    status_check: StatusCheck | None = None
    idempotent_args: tuple[str, ...] | None = None
    sandboxed: bool = False
    """True only for replay stand-ins that never touch a real system."""

    def __post_init__(self) -> None:
        if not self.parameters:
            if self.args_model is not None:
                self.parameters = self.args_model.model_json_schema()
            else:
                self.parameters = {"type": "object", "properties": {}}

    def validate(self, args: Mapping[str, Any]) -> dict[str, Any]:
        """Validate and normalise arguments.

        Raises:
            ToolArgumentError: If the arguments do not match the schema.

        """
        if self.args_model is not None:
            try:
                return self.args_model.model_validate(dict(args)).model_dump(mode="json")
            except ValidationError as exc:
                raise ToolArgumentError(
                    f"Invalid arguments for tool '{self.name}': {_short_validation(exc)}",
                    hint="Check the tool's JSON schema.",
                ) from exc
        return _validate_against_schema(self.name, self.parameters, dict(args))

    def invoke(self, args: dict[str, Any], ctx: ToolContext) -> Any:
        """Run the real handler.

        Raises:
            ReplaySafetyError: If a replay sandbox is active. Real tools can never
                run during replay; this is enforced here, not by convention.

        """
        if replay_active() and not self.sandboxed:
            raise ReplaySafetyError(
                f"Refusing to run real tool '{self.name}' inside a replay sandbox.",
                hint="Replay answers tool calls from recordings or simulators only.",
            )
        return self.handler(args, ctx)


def idempotency_key(run_id: str, step: int, tool: Tool, args: Mapping[str, Any]) -> str:
    """Derive the deterministic idempotency key for a tool call.

    The key is a hash of run ID, step number, tool name and normalised arguments,
    so a resumed run passes exactly the same key to the target system.
    """
    relevant = {k: args.get(k) for k in tool.idempotent_args} if tool.idempotent_args is not None else dict(args)
    digest = sha256_hex(canonical_json([run_id, step, tool.name, normalise(relevant)]))
    return f"rk_{digest[:40]}"


def _short_validation(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err["loc"]) or "(root)"
        parts.append(f"{loc}: {err['msg']}")
    return "; ".join(parts)


_JSON_TYPES: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "object": (dict,),
    "array": (list,),
}


def _validate_against_schema(name: str, schema: Mapping[str, Any], args: dict[str, Any]) -> dict[str, Any]:
    """Minimal JSON-schema check for tools without a pydantic model (e.g. MCP tools).

    Checks required properties and top-level property types. Anything deeper is
    left to the target system, which must validate its own inputs anyway.
    """
    required: list[str] = list(schema.get("required", []))
    missing = [r for r in required if r not in args]
    if missing:
        raise ToolArgumentError(f"Invalid arguments for tool '{name}': missing {', '.join(missing)}")
    props: Mapping[str, Any] = schema.get("properties", {})
    for key, value in args.items():
        spec = props.get(key)
        if not isinstance(spec, Mapping):
            continue
        expected = spec.get("type")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        if isinstance(expected, str) and expected in _JSON_TYPES:
            ok_types = _JSON_TYPES[expected]
            is_bool = isinstance(value, bool)
            if not isinstance(value, ok_types) or (is_bool and expected in ("integer", "number")):
                raise ToolArgumentError(f"Invalid arguments for tool '{name}': {key} must be {expected}")
    return args
