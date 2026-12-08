#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-/usr/bin/python3}"
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 exec "$PYTHON_BIN" -m pytest -q "$@"
