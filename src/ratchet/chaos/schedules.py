"""Built-in fault schedules. Schedules are data; load your own from YAML with :func:`load_schedule`."""

from __future__ import annotations

from pathlib import Path

import yaml

from ratchet.chaos.faults import FaultSchedule, FaultSpec
from ratchet.errors import ConfigError


def builtin_schedules(seed: int = 0) -> dict[str, FaultSchedule]:
    """The schedules shipped with Ratchet.

    * ``crash-mid-effect``: the process is killed right after the first
      irreversible tool ran but before its result was recorded. The worst case
      for duplicate side effects.
    * ``crash-every-effect``: like ``crash-mid-effect`` but after *every*
      irreversible call (each one once), so follow-up effects such as a
      confirmation email are also hit.
    * ``standard``: a mix of everything: the crash above, a crash before a
      model call, timeouts after a write, rate limits, 5xx errors, truncated
      tool output, model errors and slow calls.
    * ``none``: no faults (reference run).
    """
    return {
        "none": FaultSchedule(name="none", seed=seed),
        "crash-mid-effect": FaultSchedule(
            name="crash-mid-effect",
            seed=seed,
            faults=[FaultSpec(id="crash-after-irreversible", kind="crash", effect="irreversible", phase="after_call")],
        ),
        "crash-every-effect": FaultSchedule(
            name="crash-every-effect",
            seed=seed,
            faults=[FaultSpec(id="crash-after-each-irreversible", kind="crash", effect="irreversible", phase="after_call", per_step=True)],
        ),
        "standard": FaultSchedule(
            name="standard",
            seed=seed,
            faults=[
                FaultSpec(id="crash-after-irreversible", kind="crash", effect="irreversible", phase="after_call", probability=0.7),
                FaultSpec(id="crash-before-model", kind="crash", phase="before_model", probability=0.15),
                FaultSpec(id="crash-after-intent", kind="crash", effect="idempotent_write", phase="after_intent", probability=0.3),
                FaultSpec(id="timeout-after-write", kind="tool_timeout_after", effect="irreversible", probability=0.5),
                FaultSpec(id="rate-limit", kind="rate_limit", probability=0.2),
                FaultSpec(id="server-error-read", kind="server_error", effect="read", probability=0.3),
                FaultSpec(id="truncated-read", kind="malformed_output", effect="read", probability=0.2),
                FaultSpec(id="model-error", kind="model_error", probability=0.1),
                FaultSpec(id="slow", kind="slow", probability=0.1, delay_s=0.02),
            ],
        ),
    }


def load_schedule(name_or_path: str, seed: int = 0) -> FaultSchedule:
    """Return a built-in schedule by name, or load one from a YAML file."""
    builtins = builtin_schedules(seed)
    if name_or_path in builtins:
        return builtins[name_or_path]
    path = Path(name_or_path)
    if not path.exists():
        raise ConfigError(f"Unknown fault schedule '{name_or_path}'.", hint=f"Use one of {', '.join(builtins)} or a YAML file path.")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return FaultSchedule.model_validate(data)
