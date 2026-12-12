#!/usr/bin/env bash
# StudyPilot AI — the one reliable startup command.
# Starts the background worker, Django backend (8000), and Vite frontend (5173).
# Usage: ./start.sh   (Ctrl+C stops all three)
set -euo pipefail
cd "$(dirname "$0")"

# Stop stale project processes from earlier sessions first. Background
# workers hold no port, so a port check alone misses them — duplicates
# would compete for the same jobs and quota. Only processes whose working
# directory is inside this repo are touched.
for pattern in "manage.py process_ai_jobs" "manage.py runserver" "vite --host"; do
  for pid in $(pgrep -f "$pattern" 2>/dev/null || true); do
    proc_cwd=$(readlink "/proc/$pid/cwd" 2>/dev/null || true)
    case "$proc_cwd" in
      "$PWD"/*) kill "$pid" 2>/dev/null || true ;;
    esac
  done
done
sleep 1

for port in 8000 5173; do
  if ss -ltn 2>/dev/null | grep -q ":${port} "; then
    echo "Error: port ${port} is already in use. Stop the existing process first, e.g.:"
    echo "  lsof -ti:${port} | xargs kill"
    exit 1
  fi
done

# Bootstrap dependencies on a clean checkout (no-op once installed).
command -v python3 >/dev/null || { echo "Error: python3 is required."; exit 1; }
command -v npm >/dev/null || { echo "Error: npm (Node.js) is required."; exit 1; }
if [ ! -x backend/.venv/bin/python ]; then
  echo "Creating backend virtualenv..."
  python3 -m venv backend/.venv
fi
if ! backend/.venv/bin/python -c "import django" 2>/dev/null; then
  echo "Installing backend dependencies..."
  backend/.venv/bin/pip install -r backend/requirements.txt
fi
if [ ! -x frontend/node_modules/.bin/vite ]; then
  echo "Installing frontend dependencies..."
  (cd frontend && npm ci)
fi
if [ ! -f backend/.env ]; then
  echo "Note: backend/.env not found - running in demo mode (no Groq key)."
  echo "      Copy backend/.env.example to backend/.env and add your key to enable AI features."
fi

cd backend
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py process_ai_jobs &
WORKER_PID=$!
.venv/bin/python manage.py runserver --noreload 127.0.0.1:8000 &
BACKEND_PID=$!

cd ../frontend
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort &
FRONTEND_PID=$!

cleanup() {
  kill "$WORKER_PID" "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "StudyPilot AI running at http://127.0.0.1:5173 (Ctrl+C stops backend, worker, and frontend)"
wait
