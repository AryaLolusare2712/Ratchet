"""Retries with exponential backoff, full jitter and rate-limit awareness."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from ratchet.errors import ModelError, RateLimitError, TransientError

T = TypeVar("T")


@dataclass(frozen=True)
class RetryPolicy:
    """How to retry a failing call.

    Attributes:
        max_attempts: Total attempts including the first.
        base_delay_s: Delay before the first retry; doubles each attempt.
        max_delay_s: Upper bound for any single delay.
        timeout_s: Per-call timeout passed to provider SDKs.

    """

    max_attempts: int = 4
    base_delay_s: float = 0.5
    max_delay_s: float = 20.0
    timeout_s: float = 60.0

    def delay(self, attempt: int, rng: random.Random, retry_after_s: float | None = None) -> float:
        """Return the wait before retry number ``attempt`` (1-based), with full jitter.

        A server-provided ``retry_after_s`` is respected as a lower bound.
        """
        cap = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
        wait = rng.uniform(0, cap)
        if retry_after_s is not None:
            wait = max(wait, min(retry_after_s, self.max_delay_s))
        return wait


def call_with_retries(
    fn: Callable[[], T],
    policy: RetryPolicy,
    *,
    classify: Callable[[Exception], Exception | None],
    sleep: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
) -> T:
    """Call ``fn`` and retry transient failures.

    Args:
        fn: The call to make.
        policy: Retry settings.
        classify: Maps a raised exception to a :class:`RateLimitError` or
            :class:`TransientError` if it is retryable, or ``None`` if it is not.
        sleep: Injected for tests.
        rng: Injected for deterministic jitter in tests.

    Raises:
        ModelError: When all attempts fail or the error is not retryable.

    """
    rng = rng or random.Random()
    last: Exception | None = None
    for attempt in range(1, policy.max_attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - we classify and re-raise below
            retryable = classify(exc)
            last = exc
            if retryable is None or attempt == policy.max_attempts:
                break
            retry_after = retryable.retry_after_s if isinstance(retryable, RateLimitError) else None
            sleep(policy.delay(attempt, rng, retry_after))
    assert last is not None
    if isinstance(last, (RateLimitError, TransientError, ModelError)):
        raise ModelError(f"Model call failed: {last}", hint=getattr(last, "hint", "")) from last
    raise ModelError(
        f"Model call failed: {type(last).__name__}: {last}",
        hint="Check your API key, model ID and network, then run `ratchet doctor`.",
    ) from last
