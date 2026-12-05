"""Model prices used for cost accounting.

Prices are USD per one million tokens (input, output), standard tier, short
prompts. They were copied from each provider's official pricing page on
2026-12-05 (see ``docs/research-notes.md``). Prices change: override them with
``RATCHET_PRICE_OVERRIDES`` (JSON) or :func:`set_price` rather than trusting
these numbers forever. Unknown models cost ``0`` and are flagged in reports.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Price:
    """USD per one million input and output tokens."""

    input_per_mtok: float
    output_per_mtok: float


_PRICES: dict[str, Price] = {
    # Anthropic (platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-05)
    "claude-fable-5-2": Price(8.00, 40.00),
    "claude-opus-5-5": Price(4.00, 20.00),
    "claude-sonnet-5-5": Price(2.00, 10.00),
    "claude-haiku-5-5": Price(0.10, 0.50),  # prompts up to 100k tokens
    # OpenAI (developers.openai.com/api/docs/pricing, checked 2026-12-05)
    "gpt-6.2-astra": Price(8.00, 40.00),
    "gpt-6.2-sol": Price(2.00, 10.00),
    "gpt-6.1-terra": Price(1.00, 5.00),
    "gpt-6-luna": Price(0.10, 0.50),
    "gpt-5.6-luna": Price(0.20, 1.20),
    # Google Gemini (aistudio.google.com/docs/pricing, checked 2026-12-05)
    "gemini-3.8-flash": Price(0.75, 3.75),  # rises to 1.50 / 7.50 on 2027-01-01
    "gemini-3.6-flash": Price(0.75, 3.75),
    "gemini-3.5-flash-lite": Price(0.30, 2.50),
    # Offline scripted model: free.
    "scripted": Price(0.0, 0.0),
}


def get_price(model: str) -> Price | None:
    """Return the price for ``model``, or ``None`` if it is unknown."""
    return _PRICES.get(model)


def set_price(model: str, input_per_mtok: float, output_per_mtok: float) -> None:
    """Add or override the price of a model (for example a local model, or a price change)."""
    _PRICES[model] = Price(input_per_mtok, output_per_mtok)


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return the cost in USD of a call, or ``0.0`` for unknown models."""
    price = _PRICES.get(model)
    if price is None:
        return 0.0
    return (input_tokens * price.input_per_mtok + output_tokens * price.output_per_mtok) / 1_000_000


def known_models() -> list[str]:
    """Return all models with a known price."""
    return sorted(_PRICES)
