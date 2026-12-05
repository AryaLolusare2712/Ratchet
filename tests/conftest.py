"""Shared fixtures."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from helpers import Bank
from ratchet.journal.store import SQLiteJournal
from ratchet.storage import Database

# Never let a developer's real keys or settings leak into tests.
for _var in (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "OPENAI_COMPAT_API_KEY",
    "RATCHET_PROVIDER",
    "RATCHET_MODEL",
    "RATCHET_HOME",
    "RATCHET_OTEL_ENABLED",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
):
    if not os.environ.get("RATCHET_LIVE_TESTS"):
        os.environ.pop(_var, None)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Database]:
    database = Database(tmp_path / "test.db", durability="normal")
    yield database
    database.close()


@pytest.fixture
def journal(db: Database) -> SQLiteJournal:
    return SQLiteJournal(db)


@pytest.fixture
def bank() -> Bank:
    return Bank()


@pytest.fixture(autouse=True)
def _isolated_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run every test in its own directory so no .env or .ratchet/ is picked up."""
    monkeypatch.chdir(tmp_path)
