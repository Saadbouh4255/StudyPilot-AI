#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PYTHON="${PYTHON:-.venv/bin/python}"
"$PYTHON" manage.py migrate --noinput
"$PYTHON" manage.py process_ai_jobs &
worker_pid=$!
cleanup() {
  kill "$worker_pid" 2>/dev/null || true
  wait "$worker_pid" 2>/dev/null || true
}
trap cleanup EXIT
"$PYTHON" manage.py runserver --noreload 127.0.0.1:8000
