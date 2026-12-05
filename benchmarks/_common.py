"""Shared helpers for the benchmark scripts: run metadata and result files."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import ratchet

RESULTS = Path(__file__).resolve().parent / "results"
SCRIPTED_LABEL = "Scripted model, demonstrates mechanics only. These numbers are not a measurement of any real model."


def git_commit() -> str:
    """Current commit (with a ``-dirty`` suffix when the tree has uncommitted changes)."""
    root = Path(__file__).resolve().parents[1]
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return sha + ("-dirty" if dirty else "")


def metadata(command: list[str], provider: str = "scripted") -> dict[str, Any]:
    """Facts needed to reproduce a run."""
    return {
        "command": " ".join(["python", *command]),
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "ratchet_version": ratchet.__version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "provider": provider,
        "label": {"scripted": SCRIPTED_LABEL, "dry-run": "Dry run: no model was called."}.get(provider, f"Real model run ({provider})."),
    }


def save(name: str, data: dict[str, Any], markdown: str) -> tuple[Path, Path]:
    """Write ``results/<name>.json`` and ``results/<name>.md``."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    jpath, mpath = RESULTS / f"{name}.json", RESULTS / f"{name}.md"
    jpath.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    mpath.write_text(markdown.rstrip() + "\n", encoding="utf-8", newline="\n")
    return jpath, mpath


def pct(x: float | None, digits: int = 1) -> str:
    """Format a fraction as a percentage."""
    return "-" if x is None else f"{x * 100:.{digits}f}%"


def table(header: list[str], rows: list[list[Any]]) -> str:
    """A Markdown table."""
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)
