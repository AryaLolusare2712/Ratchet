#!/usr/bin/env bash
# Fresh-install check: clone the committed repository into a temporary
# directory, build a wheel, install it into a brand-new virtual environment
# and run the CLI offline. Proves the package works outside this checkout.
#
# Usage:  bash scripts/fresh_install.sh          (needs git and uv)
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

echo "==> cloning committed HEAD into $WORK/src"
git clone --quiet "$REPO" "$WORK/src"
cd "$WORK/src"

echo "==> building wheel"
uv build --wheel --out-dir "$WORK/dist" >/dev/null

echo "==> installing into a fresh virtual environment"
uv venv --quiet "$WORK/venv"
if [ -x "$WORK/venv/bin/python" ]; then PY="$WORK/venv/bin/python"; BIN="$WORK/venv/bin"; else PY="$WORK/venv/Scripts/python.exe"; BIN="$WORK/venv/Scripts"; fi
uv pip install --quiet --python "$PY" "$WORK"/dist/*.whl

echo "==> running the CLI offline from an empty directory"
mkdir "$WORK/run" && cd "$WORK/run"
"$BIN/ratchet" --version
"$BIN/ratchet" doctor
"$BIN/ratchet" init -d itdesk
"$BIN/ratchet" eval -d itdesk --repeats 1 --split held_out
"$BIN/ratchet" run -d itdesk --task it-001-reset_ok
"$PY" -c "import ratchet; print('import ok', ratchet.__version__)"

echo "==> fresh install OK"
