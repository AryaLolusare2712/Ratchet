"""Reliability metrics and statistics.

* ``pass@k``: probability that at least one of ``k`` attempts succeeds, using the
  unbiased estimator ``1 - C(n-c, k) / C(n, k)`` (Chen et al., 2021).
* ``pass^k``: probability that *all* ``k`` attempts succeed, estimated as
  ``C(c, k) / C(n, k)`` (tau-bench, Yao et al., 2024). This is the metric that
  matters for agents taking real actions: it drops quickly when an agent is
  only sometimes right.
* Confidence intervals use a percentile bootstrap over *tasks* (tasks are the
  unit of sampling; repeated attempts of one task are not independent).
* Paired comparison of two harness versions uses a paired bootstrap over tasks
  of the difference in per-task success rate (same tasks, same seeds).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ratchet._util import seeded_random


def pass_at_k(n: int, c: int, k: int) -> float:
    """Unbiased pass@k for one task with ``c`` successes out of ``n`` attempts."""
    if k <= 0 or n <= 0 or k > n:
        raise ValueError("need 0 < k <= n")
    if n - c < k:
        return 1.0
    return 1.0 - math.comb(n - c, k) / math.comb(n, k)


def pass_hat_k(n: int, c: int, k: int) -> float:
    """pass^k for one task: chance that ``k`` attempts drawn without replacement all succeed."""
    if k <= 0 or n <= 0 or k > n:
        raise ValueError("need 0 < k <= n")
    return math.comb(c, k) / math.comb(n, k)


@dataclass(frozen=True)
class Interval:
    """A point estimate with a confidence interval."""

    mean: float
    low: float
    high: float

    def fmt(self, pct: bool = True) -> str:
        """Format as ``72.0% [61.3, 81.2]``."""
        if pct:
            return f"{self.mean * 100:.1f}% [{self.low * 100:.1f}, {self.high * 100:.1f}]"
        return f"{self.mean:.3f} [{self.low:.3f}, {self.high:.3f}]"


def bootstrap_mean(values: Sequence[float], iterations: int = 2000, confidence: float = 0.95, seed: int = 0) -> Interval:
    """Percentile-bootstrap confidence interval of the mean of ``values``."""
    if not values:
        return Interval(0.0, 0.0, 0.0)
    rng = seeded_random("bootstrap", seed, len(values))
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iterations))
    alpha = (1 - confidence) / 2
    lo = means[int(alpha * (iterations - 1))]
    hi = means[int((1 - alpha) * (iterations - 1))]
    return Interval(sum(values) / n, lo, hi)


def paired_difference(
    before: Sequence[float], after: Sequence[float], iterations: int = 2000, confidence: float = 0.95, seed: int = 0
) -> Interval:
    """Bootstrap interval of ``mean(after - before)`` over paired tasks."""
    if len(before) != len(after):
        raise ValueError("paired samples must have equal length")
    diffs = [a - b for a, b in zip(after, before, strict=True)]
    return bootstrap_mean(diffs, iterations, confidence, seed)


def wilson_interval(successes: int, n: int, z: float = 1.96) -> Interval:
    """Wilson score interval for a proportion (used for small counts such as divergence rates)."""
    if n == 0:
        return Interval(0.0, 0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return Interval(p, max(0.0, centre - half), min(1.0, centre + half))
