#!/usr/bin/env sh
set -eu

cd "$(dirname "$0")/.."

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi

.venv/bin/python -m pip install -e '.[dev]'
exec .venv/bin/python -m uvicorn assure_domain.web.app:app --host 127.0.0.1 --port 8000
