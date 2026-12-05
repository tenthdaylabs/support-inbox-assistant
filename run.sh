#!/usr/bin/env sh
# Start the support inbox assistant: creates .venv on first run, installs it, starts the app.
# With no argument it runs the demo on the invented sample shop. Give a workspace folder to use your own data:
#   ./run.sh                  demo
#   ./run.sh my-shop          your workspace (make one with: .venv/bin/support-inbox init my-shop)
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e .
if [ -n "$1" ]; then
  exec .venv/bin/support-inbox serve "$1"
else
  exec .venv/bin/support-inbox demo
fi
