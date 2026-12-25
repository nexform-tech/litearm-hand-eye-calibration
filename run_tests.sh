#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
source ./runtime.sh
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 exec "$PYTHON_BIN" -m pytest -q "$@"
