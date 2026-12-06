"""The Ollama context-length check used by `ratchet doctor` (no network: the HTTP fetch is faked)."""

from __future__ import annotations

import urllib.error
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ratchet.cli._common import state
from ratchet.cli.main import app
from ratchet.models import ollama
from ratchet.models.ollama import OLLAMA_MIN_CONTEXT, check_ollama, ollama_root


def fake(ps: list[dict[str, Any]] | Exception | None = None, version: str = "0.40.21") -> Any:
    calls: list[str] = []

    def fetch(url: str) -> Any:
        calls.append(url)
        if url.endswith("/api/version"):
            return {"version": version}
        if isinstance(ps, Exception):
            raise ps
        return {"models": ps or []}

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def loaded(name: str, ctx: int) -> dict[str, Any]:
    return {"name": name, "model": name, "size": 1, "size_vram": 1, "context_length": ctx}


@pytest.mark.parametrize(
    ("base", "root"),
    [
        ("http://localhost:11434/v1", "http://localhost:11434"),
        ("http://localhost:11434/v1/", "http://localhost:11434"),
        ("http://gpu-box:11434", "http://gpu-box:11434"),
    ],
)
def test_root_is_derived_from_the_openai_base_url(base: str, root: str) -> None:
    assert ollama_root(base) == root


def test_loaded_model_with_enough_context_is_ok() -> None:
    fetch = fake([loaded("qwen3:4b", 16384)])
    r = check_ollama("http://localhost:11434/v1", "qwen3:4b", fetch=fetch, env={})
    assert r.ok
    assert r.context_length == 16384
    assert r.version == "0.40.21"
    assert "ollama ps" in r.source
    assert fetch.calls == ["http://localhost:11434/api/version", "http://localhost:11434/api/ps"]


def test_default_4k_context_is_flagged() -> None:
    r = check_ollama("http://localhost:11434/v1", "qwen3:4b", fetch=fake([loaded("qwen3:4b", 4096)]), env={})
    assert not r.ok
    assert r.context_length == 4096
    assert r.warning is not None
    assert "too small" in r.warning
    assert "OLLAMA_CONTEXT_LENGTH=16384" in r.warning


def test_boundary_value_is_accepted() -> None:
    r = check_ollama("http://x/v1", "m", fetch=fake([loaded("m:latest", OLLAMA_MIN_CONTEXT)]), env={})
    assert r.ok


def test_untagged_model_name_matches_latest_and_other_models_are_ignored() -> None:
    fetch = fake([loaded("llama3.2:1b", 2048), loaded("qwen3:latest", 32768)])
    r = check_ollama("http://x/v1", "qwen3", fetch=fetch, env={})
    assert r.context_length == 32768
    assert r.ok


def test_falls_back_to_the_environment_variable_when_the_model_is_not_loaded() -> None:
    r = check_ollama("http://x/v1", "qwen3:4b", fetch=fake([]), env={"OLLAMA_CONTEXT_LENGTH": "4096"})
    assert r.context_length == 4096
    assert "may have been started with another value" in r.source
    assert r.warning is not None
    assert "too small" in r.warning


def test_unknown_context_warns_with_the_fix() -> None:
    r = check_ollama("http://x/v1", "qwen3:4b", fetch=fake(urllib.error.URLError("ps failed")), env={"OLLAMA_CONTEXT_LENGTH": "lots"})
    assert r.reachable
    assert r.context_length is None
    assert r.warning is not None
    assert "Could not see the context length" in r.warning
    assert "4096" in r.warning


def test_unreachable_server_is_reported_not_raised() -> None:
    def down(url: str) -> Any:
        raise urllib.error.URLError("connection refused")

    r = check_ollama("http://localhost:11434/v1", "qwen3:4b", fetch=down, env={})
    assert not r.reachable
    assert not r.ok
    assert r.warning is not None
    assert "No Ollama server answered" in r.warning


def test_real_fetch_reports_connection_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*a: Any, **k: Any) -> Any:
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(ollama.urllib.request, "urlopen", refuse)
    assert not check_ollama("http://127.0.0.1:9/v1", "m", env={}).reachable


def test_doctor_shows_the_ollama_warning(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("RATCHET_PROVIDER", "openai_compatible")
    monkeypatch.setenv("RATCHET_OPENAI_COMPAT_MODEL", "qwen3:4b")
    monkeypatch.setattr(ollama.check_ollama, "__kwdefaults__", {"fetch": fake([loaded("qwen3:4b", 4096)]), "env": {}})
    try:
        result = CliRunner().invoke(app, ["--home", str(tmp_path / "ws"), "doctor"])
    finally:
        state.close()
        state.home = None
    assert result.exit_code == 0, result.output
    assert "ollama context length" in result.output
    assert "4096" in result.output
    assert "Warning:" in result.output
    assert "too small" in result.output


def test_doctor_skips_the_check_for_other_providers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def boom(url: str) -> Any:
        raise AssertionError("doctor must not contact Ollama when it is not configured")

    monkeypatch.setattr(ollama.check_ollama, "__kwdefaults__", {"fetch": boom, "env": {}})
    try:
        result = CliRunner().invoke(app, ["--home", str(tmp_path / "ws"), "doctor"])
    finally:
        state.close()
        state.home = None
    assert result.exit_code == 0, result.output
    assert "ollama" not in result.output.lower()


def test_placeholder_ollama_key_is_not_treated_as_a_secret() -> None:
    from ratchet.config import RatchetSettings

    s = RatchetSettings(OPENAI_COMPAT_API_KEY="ollama", ANTHROPIC_API_KEY="sk-ant-real-looking-key")  # pyright: ignore[reportCallIssue]
    assert "ollama" not in s.secret_values()
    assert "sk-ant-real-looking-key" in s.secret_values()
    real = RatchetSettings(OPENAI_COMPAT_API_KEY="vllm-shared-token-123")  # pyright: ignore[reportCallIssue]
    assert "vllm-shared-token-123" in real.secret_values()
