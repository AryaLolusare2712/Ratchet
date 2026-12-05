"""Versioned storage for harness specs: history, diff and one-command rollback.

Layout on disk (one folder per spec name)::

    <root>/<name>/v0001.yaml
    <root>/<name>/v0002.yaml
    <root>/<name>/HEAD            # text file containing the current version number
    <root>/<name>/history.jsonl   # one JSON line per version: action, note, parent

Versions are never edited or deleted. A rollback creates a *new* version whose
content equals an older one, so history stays linear and auditable.
"""

from __future__ import annotations

import difflib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from ratchet._util import now_iso
from ratchet.errors import NotFoundError
from ratchet.spec.model import HarnessSpec, load_spec


@dataclass(frozen=True)
class SpecVersion:
    """One entry of a spec's history."""

    version: int
    action: str
    note: str
    parent: int | None
    content_hash: str
    created_at: str


class SpecStore:
    """Stores every version of every spec under ``root``."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, name: str) -> Path:
        return self.root / name

    def exists(self, name: str) -> bool:
        """True if a spec called ``name`` has been initialised."""
        return (self._dir(name) / "HEAD").exists()

    def init(self, spec: HarnessSpec, note: str = "initial version") -> HarnessSpec:
        """Store ``spec`` as version 1 if the spec does not exist yet; return the current version."""
        if self.exists(spec.name):
            return self.current(spec.name)
        return self._write(spec.model_copy(update={"version": 1}), action="init", note=note, parent=None)

    def current_version(self, name: str) -> int:
        """Return the current version number."""
        head = self._dir(name) / "HEAD"
        if not head.exists():
            raise NotFoundError(f"No spec named '{name}'.", hint="Initialise it with `ratchet init` or by running an eval.")
        return int(head.read_text(encoding="utf-8").strip())

    def current(self, name: str) -> HarnessSpec:
        """Return the current version of a spec."""
        return self.get(name, self.current_version(name))

    def get(self, name: str, version: int) -> HarnessSpec:
        """Return a specific version."""
        path = self._dir(name) / f"v{version:04d}.yaml"
        if not path.exists():
            raise NotFoundError(f"Spec '{name}' has no version {version}.", hint=f"See `ratchet spec history {name}`.")
        return load_spec(path)

    def commit(self, spec: HarnessSpec, note: str, action: str = "commit") -> HarnessSpec:
        """Store ``spec`` as the next version and make it current."""
        parent = self.current_version(spec.name)
        latest = max(v.version for v in self.history(spec.name))
        return self._write(spec.model_copy(update={"version": latest + 1}), action=action, note=note, parent=parent)

    def rollback(self, name: str, to_version: int, note: str = "") -> HarnessSpec:
        """Make the content of ``to_version`` current again, as a new version."""
        old = self.get(name, to_version)
        return self.commit(old, note=note or f"rollback to v{to_version}", action=f"rollback:{to_version}")

    def history(self, name: str) -> list[SpecVersion]:
        """Return all versions, oldest first."""
        path = self._dir(name) / "history.jsonl"
        if not path.exists():
            return []
        out: list[SpecVersion] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                out.append(SpecVersion(**d))
        return out

    def diff(self, name: str, a: int, b: int) -> str:
        """Return a unified diff between two versions."""
        return diff_specs(self.get(name, a), self.get(name, b))

    def _write(self, spec: HarnessSpec, action: str, note: str, parent: int | None) -> HarnessSpec:
        d = self._dir(spec.name)
        d.mkdir(parents=True, exist_ok=True)
        _atomic_write(d / f"v{spec.version:04d}.yaml", spec.to_yaml())
        entry = SpecVersion(spec.version, action, note, parent, spec.content_hash(), now_iso())
        with (d / "history.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.__dict__) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        _atomic_write(d / "HEAD", str(spec.version))
        return spec


def diff_specs(old: HarnessSpec, new: HarnessSpec) -> str:
    """Readable unified diff of two specs (version numbers excluded)."""
    a = old.model_copy(update={"version": 0}).to_yaml().splitlines(keepends=True)
    b = new.model_copy(update={"version": 0}).to_yaml().splitlines(keepends=True)
    return "".join(difflib.unified_diff(a, b, fromfile=f"{old.name} v{old.version}", tofile=f"{new.name} v{new.version}"))


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
