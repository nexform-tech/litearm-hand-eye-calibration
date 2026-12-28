#!/usr/bin/env bash
# First launch provisions the same environment used by run.sh.
set -euo pipefail
cd "$(dirname "$0")"
export HAND_EYE_VENV="${HAND_EYE_VENV:-$HOME/.venvs/handeye_studio_light}"
unset PYTHON_BIN PYTHONPATH PYTHONHOME
if [[ ! -f "$HAND_EYE_VENV/.handeye-ready" || ! -x "$HAND_EYE_VENV/bin/python" \
      || ! -x "$HAND_EYE_VENV/bin/handeye-studio" ]] \
    || ! "$HAND_EYE_VENV/bin/python" -c "import handeye_studio" >/dev/null 2>&1; then
    bash ./install.sh
fi
exec bash ./run.sh "$@"
