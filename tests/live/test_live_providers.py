"""Live calls to real model providers.

These tests are skipped unless ``RATCHET_LIVE_TESTS=1`` is set *and* the
provider's API key is configured (in the environment or ``.env``). Each test
makes a handful of small calls behind a $0.05 cost cap. Run them with::

    RATCHET_LIVE_TESTS=1 uv run pytest tests/live -m live
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ratchet.config import RatchetSettings, load_settings
from ratchet.core.agent import Agent
from ratchet.domain import load_domain
from ratchet.journal.store import RunStatus, SQLiteJournal
from ratchet.models.base import Message, ModelRequest, ToolSpec
from ratchet.models.budget import BudgetedModel
from ratchet.models.factory import create_provider

pytestmark = pytest.mark.live

REPO = Path(__file__).resolve().parents[2]
PROVIDERS = {
    "anthropic": "anthropic_api_key",
    "openai": "openai_api_key",
    "gemini": "gemini_api_key",
    "openai_compatible": "openai_compat_model",
}


def _settings() -> RatchetSettings:
    env = REPO / ".env"
    return load_settings(env if env.exists() else None)


def _skip_unless_configured(provider: str) -> RatchetSettings:
    if os.environ.get("RATCHET_LIVE_TESTS") != "1":
        pytest.skip("set RATCHET_LIVE_TESTS=1 to run live provider tests")
    settings = _settings()
    if getattr(settings, PROVIDERS[provider]) is None:
        pytest.skip(f"{provider} is not configured")
    return settings


@pytest.mark.parametrize("provider", list(PROVIDERS))
def test_provider_answers_and_calls_a_tool(provider: str) -> None:
    settings = _skip_unless_configured(provider)
    model = BudgetedModel(create_provider(settings, provider=provider), max_cost_usd=0.05)  # type: ignore[arg-type]
    tool = ToolSpec(
        name="get_weather",
        description="Current weather for a city.",
        parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    )
    resp = model.complete(
        ModelRequest(
            model=model.model,
            system="Use the get_weather tool to answer weather questions.",
            messages=[Message(role="user", text="What is the weather in Lisbon right now?")],
            tools=[tool],
            max_output_tokens=300,
        )
    )
    assert resp.tool_calls, resp.text
    assert resp.tool_calls[0].name == "get_weather"
    assert "lisbon" in str(resp.tool_calls[0].arguments).lower()
    assert resp.usage.input_tokens > 0


@pytest.mark.parametrize("provider", list(PROVIDERS))
def test_provider_completes_an_itdesk_task(provider: str) -> None:
    settings = _skip_unless_configured(provider)
    model = BudgetedModel(create_provider(settings, provider=provider), max_cost_usd=0.05)  # type: ignore[arg-type]
    domain = load_domain("itdesk")
    task = domain.suite().get("it-001-reset_ok")
    env = domain.create_environment(task)
    try:
        agent = Agent(spec=domain.default_spec(), model=model, tools=domain.tools(), journal=SQLiteJournal(":memory:"), env=env)
        result = agent.run(task.input)
    finally:
        env.close()
    assert result.status in (RunStatus.COMPLETED, RunStatus.ESCALATED), result.reason
    assert model.spent_usd <= 0.05 + 0.01
