#!/usr/bin/env bash
# Set up the Python environment on Ubuntu or WSL2. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."
if ! command -v make >/dev/null || ! python3 -c 'import ensurepip, venv' 2>/dev/null; then
    sudo apt-get update
    sudo apt-get install -y python3-venv make
fi
[ -x .venv/bin/pip ] || python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
echo "Ready. Run: make test"
