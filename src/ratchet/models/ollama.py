"""Checks for running Ratchet against a local Ollama server.

Ratchet talks to Ollama through its OpenAI-compatible endpoint
(``http://localhost:11434/v1``). That endpoint has no way to set the context
size per request, so the server's setting applies: Ollama documents a 4096-token
default on GPUs with less than 24 GiB of VRAM. A prompt that does not fit is
shortened by the server, which can cut off the harness instructions.

``ratchet doctor`` calls :func:`check_ollama` to read the context length that the
server actually uses (``GET /api/ps``, field ``context_length``) and to warn when
it looks too small.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

OLLAMA_MIN_CONTEXT = 8192
"""Below this, doctor warns.

Measured with the bundled suites: the largest request Ratchet builds (system
prompt, tool schemas and conversation, scripted run over every task) is about
6,100 characters, roughly 1,500-2,000 tokens, and each call reserves 1,024
output tokens. Real models write longer turns than the scripted model, and the
chat template adds its own tokens, so 8,192 is the smallest size with headroom.
"""

OLLAMA_RECOMMENDED_CONTEXT = 16384
"""The value the docs and the warning suggest."""

FetchJSON = Callable[[str], Any]


def _get_json(url: str, timeout: float = 2.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 - URL comes from the user's own settings
        return json.loads(resp.read().decode("utf-8"))


def ollama_root(base_url: str) -> str:
    """The server root for Ollama's native API, from an OpenAI-compatible base URL."""
    root = base_url.strip().rstrip("/")
    return root[: -len("/v1")] if root.endswith("/v1") else root


def _with_tag(name: str) -> str:
    return name if ":" in name.rsplit("/", 1)[-1] else f"{name}:latest"


@dataclass(frozen=True)
class OllamaCheck:
    """What doctor learned about the Ollama server."""

    root: str
    reachable: bool
    version: str | None = None
    context_length: int | None = None
    source: str = ""
    warning: str | None = None

    @property
    def ok(self) -> bool:
        """True when the server answered and its context length is large enough."""
        return self.reachable and self.warning is None


def check_ollama(
    base_url: str,
    model: str | None,
    *,
    fetch: FetchJSON = _get_json,
    env: Mapping[str, str] | None = None,
) -> OllamaCheck:
    """Find the context length an Ollama server uses for ``model`` and judge it.

    Order of evidence:

    1. ``GET /api/ps``: the ``context_length`` of the model if it is loaded (exact).
    2. ``OLLAMA_CONTEXT_LENGTH`` in this process's environment (the server may
       have been started with a different value, so this is reported as such).
    3. Otherwise the size is unknown and the warning explains how to set it.

    Never raises: network or parsing problems are reported in the result.
    """
    environ = os.environ if env is None else env
    root = ollama_root(base_url)
    fix = (
        f"Set OLLAMA_CONTEXT_LENGTH={OLLAMA_RECOMMENDED_CONTEXT} (or more) for the Ollama server and restart it; "
        "see docs/guides/local-models-ollama.md."
    )
    try:
        version = str(fetch(f"{root}/api/version").get("version", "unknown"))
    except (urllib.error.URLError, OSError, ValueError, AttributeError) as exc:
        return OllamaCheck(
            root,
            reachable=False,
            warning=f"No Ollama server answered at {root} ({type(exc).__name__}). Start Ollama, "
            "or ignore this if OPENAI_COMPAT_BASE_URL points to another OpenAI-compatible server.",
        )

    context: int | None = None
    source = ""
    try:
        wanted = _with_tag(model) if model else None
        for entry in fetch(f"{root}/api/ps").get("models", []) or []:
            names = {_with_tag(str(entry.get("name", ""))), _with_tag(str(entry.get("model", "")))}
            if (wanted is None or wanted in names) and isinstance(entry.get("context_length"), int):
                context, source = int(entry["context_length"]), f"loaded model {entry.get('name')} (ollama ps)"
                break
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        pass
    if context is None:
        raw = environ.get("OLLAMA_CONTEXT_LENGTH", "").strip()
        if raw.isdigit():
            context, source = int(raw), "OLLAMA_CONTEXT_LENGTH in this shell (the server may have been started with another value)"

    if context is None:
        warning = (
            "Could not see the context length: the model is not loaded and OLLAMA_CONTEXT_LENGTH is not set here. "
            "Ollama's documented default is 4096 tokens on GPUs with under 24 GiB of VRAM, which is too small for "
            f"Ratchet. {fix} Then load the model once (ollama run MODEL) and run doctor again to confirm."
        )
    elif context < OLLAMA_MIN_CONTEXT:
        warning = (
            f"Context length {context} is too small: Ratchet needs at least {OLLAMA_MIN_CONTEXT} tokens, and Ollama "
            f"shortens prompts that do not fit, which can cut off the harness instructions. {fix}"
        )
    else:
        warning = None
    return OllamaCheck(root, reachable=True, version=version, context_length=context, source=source, warning=warning)
