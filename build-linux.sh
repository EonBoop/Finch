#!/usr/bin/env bash
# Build the standalone Linux executable: dist/finch
# Uses .venv (created if missing) and installs PyInstaller into it.
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
if [ ! -x .venv/bin/python ]; then
    echo "creating .venv with $PY"
    "$PY" -m venv .venv
fi
.venv/bin/python -m pip install -q -e '.[build]'
.venv/bin/python scripts/build_exe.py
