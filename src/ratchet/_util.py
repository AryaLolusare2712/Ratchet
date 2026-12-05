"""Small internal helpers: canonical JSON, hashing, ids and time."""

from __future__ import annotations

import hashlib
import json
import random
import time
import uuid
from datetime import UTC, datetime
from typing import Any


def canonical_json(value: Any) -> str:
    """Serialise ``value`` to JSON with sorted keys and no insignificant whitespace.

    Two values that are equal as JSON always produce the same string, which makes
    the output safe to hash for idempotency keys and request fingerprints.
    """
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def normalise(value: Any) -> Any:
    """Normalise a JSON-like value so that semantically equal arguments hash equally.

    Strings are stripped, floats that are whole numbers become ints, and dict keys
    are sorted (by :func:`canonical_json`).
    """
    if isinstance(value, dict):
        return {str(k): normalise(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    if isinstance(value, (list, tuple)):
        return [normalise(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def sha256_hex(text: str) -> str:
    """Return the hex SHA-256 digest of ``text`` encoded as UTF-8."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def new_id(prefix: str) -> str:
    """Return a new random identifier such as ``run_3f2a9c1b7d4e``."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def monotonic() -> float:
    """Return a monotonic clock reading in seconds."""
    return time.monotonic()


def seeded_random(*parts: object) -> random.Random:
    """Return a :class:`random.Random` seeded deterministically from ``parts``."""
    seed = int(sha256_hex("|".join(str(p) for p in parts))[:16], 16)
    return random.Random(seed)


def stable_fraction(*parts: object) -> float:
    """Return a deterministic number in ``[0, 1)`` derived from ``parts``."""
    return int(sha256_hex("|".join(str(p) for p in parts))[:13], 16) / float(16**13)
