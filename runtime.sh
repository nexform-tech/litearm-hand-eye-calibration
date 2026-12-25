# Shared interpreter selection. Source after changing to the project directory.
if [[ -z "${PYTHON_BIN:-}" ]]; then
    if [[ -n "${HAND_EYE_VENV:-}" ]]; then
        PYTHON_BIN="$HAND_EYE_VENV/bin/python"
    elif [[ -f "$HOME/.venvs/handeye_studio_light/.handeye-ready" && -x "$HOME/.venvs/handeye_studio_light/bin/python" ]]; then
        PYTHON_BIN="$HOME/.venvs/handeye_studio_light/bin/python"
    elif [[ -x ./.venv/bin/python ]]; then
        PYTHON_BIN=./.venv/bin/python
    elif [[ -x "$HOME/.venvs/handeye_studio/bin/python" ]]; then
        PYTHON_BIN="$HOME/.venvs/handeye_studio/bin/python"
    else
        PYTHON_BIN=/usr/bin/python3
    fi
fi
