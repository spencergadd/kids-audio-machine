#!/usr/bin/env bash
# Run the app on your laptop for testing. Opens on http://127.0.0.1:8080
# (set KAM_HOST=0.0.0.0 to reach it from another device on your network).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  echo "Creating virtual environment…"
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 .venv
    uv pip install --python .venv/bin/python -r requirements.txt
  else
    python3 -m venv .venv
    .venv/bin/pip install -r requirements.txt
  fi
fi

export KAM_HOST="${KAM_HOST:-127.0.0.1}"
export KAM_PORT="${KAM_PORT:-8080}"
exec .venv/bin/python -m server
