"""Redaction of secrets and sensitive fields before anything leaves the process.

The redactor runs on every trace attribute, recording, report and error
message. It removes:

* exact values of configured secrets (API keys loaded from ``.env``);
* strings that look like well-known credential formats (Anthropic, OpenAI,
  Google, Langfuse keys, bearer tokens, basic-auth headers);
* the values of sensitive fields such as ``password`` or ``card_number``,
  matched by key name anywhere in nested data.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

REDACTED = "[REDACTED]"

DEFAULT_SENSITIVE_FIELDS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "api_key",
        "apikey",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "card_number",
        "cvv",
        "cvc",
        "ssn",
        "temporary_password",
    }
)

_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-(?:proj-|svcacct-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"(?:pk|sk)-lf-[A-Za-z0-9\-]{8,}"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=\-]{12,}"),
    re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{12,}"),
)


class Redactor:
    """Removes secrets from strings and nested data.

    Args:
        secrets: Exact secret values to remove wherever they appear.
        sensitive_fields: Extra field names whose values are always redacted.

    """

    def __init__(self, secrets: Iterable[str] = (), sensitive_fields: Iterable[str] = ()) -> None:
        self._secrets = sorted({s for s in secrets if len(s) >= 6}, key=len, reverse=True)
        self._fields = DEFAULT_SENSITIVE_FIELDS | {f.lower() for f in sensitive_fields}

    def text(self, value: str) -> str:
        """Redact a string."""
        for s in self._secrets:
            if s in value:
                value = value.replace(s, REDACTED)
        for pat in _PATTERNS:
            value = pat.sub(REDACTED, value)
        return value

    def data(self, value: Any) -> Any:
        """Redact nested dicts, lists and strings; other values pass through."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for k, v in value.items():  # pyright: ignore[reportUnknownVariableType]
                key = str(k)  # pyright: ignore[reportUnknownArgumentType]
                out[key] = REDACTED if key.lower() in self._fields and v not in (None, "") else self.data(v)
            return out
        if isinstance(value, (list, tuple)):
            return [self.data(v) for v in value]  # pyright: ignore[reportUnknownVariableType]
        return value

    def is_sensitive_field(self, name: str) -> bool:
        """True if values of field ``name`` are always redacted."""
        return name.lower() in self._fields


NULL_REDACTOR = Redactor()
"""A redactor with only the built-in patterns and field names."""
