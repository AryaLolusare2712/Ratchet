"""The shipped example scripts run offline and do what they claim."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.slow
def test_wrap_existing_agent_example_sends_the_invoice_once(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO / "examples" / "wrap_existing_agent.py")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "Invoices sent in total: 1" in proc.stdout
    assert "reconciled from the status check" in proc.stdout
