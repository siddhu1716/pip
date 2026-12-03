#!/bin/bash
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
cd "$(dirname "$0")/.."
runtime="$HOME/Library/Application Support/Pip/DesktopRuntime"
for python in "${PIP_DESKTOP_PYTHON:-${PIP_PYTHON:-}}" /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 "$(command -v python3 || true)"; do
    if [[ -x "$python" ]] && "$python" -c 'import tkinter, sys; assert sys.version_info >= (3, 12)' 2>/dev/null; then
        break
    fi
    python=""
done
if [[ -z "$python" ]]; then
    echo "Install Python 3.12 or later with Tk from python.org, then run setup again." >&2
    exit 1
fi
# pip also interprets PIP_PYTHON as an instruction to install into another interpreter.
unset PIP_PYTHON
mkdir -p "$runtime"
"$python" -m venv "$runtime/venv"
python="$runtime/venv/bin/python3"
"$python" -m pip install --disable-pip-version-check -r macos/requirements.txt
export SSL_CERT_FILE="${SSL_CERT_FILE:-$("$python" -m certifi)}"
"$python" scripts/setup_dictation.py
"$python" scripts/setup_wake.py
"$python" -c 'from pip_speech import install; install()'
"$python" scripts/setup_local.py
touch "$runtime/desktop-v1.ready"
echo "Full desktop ready. Quit and reopen Pip.app."
