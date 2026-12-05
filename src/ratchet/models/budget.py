"""A spending cap for real model calls."""

from __future__ import annotations

import threading

from ratchet.errors import CostCapExceededError
from ratchet.models.base import ModelProvider, ModelRequest, ModelResponse


class BudgetedModel:
    """Wraps a provider and stops calling it once ``max_cost_usd`` has been spent.

    The check happens *before* each call, so the total can exceed the cap by at
    most one call. Costs come from the provider's response (token counts times
    the price table; see :mod:`ratchet.models.pricing`).

    Args:
        inner: The provider to wrap.
        max_cost_usd: Cap in US dollars for the lifetime of this wrapper.

    """

    def __init__(self, inner: ModelProvider, max_cost_usd: float) -> None:
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self.max_cost_usd = max_cost_usd
        self.spent_usd = 0.0
        self.calls = 0
        self._lock = threading.Lock()

    def complete(self, request: ModelRequest) -> ModelResponse:
        """Call the wrapped model unless the cap has been reached."""
        with self._lock:
            if self.spent_usd >= self.max_cost_usd:
                raise CostCapExceededError(
                    f"Cost cap reached: ${self.spent_usd:.4f} spent of ${self.max_cost_usd:.2f}.",
                    hint="Raise RATCHET_MAX_COST_USD (or pass --max-cost) if you want to spend more.",
                )
        response = self.inner.complete(request)
        with self._lock:
            self.spent_usd += response.cost_usd
            self.calls += 1
        return response
