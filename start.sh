#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8787}"
echo "Starting Viswashanthi High School Fee Management Software on http://localhost:${PORT} ..."
exec python3 app.py "$PORT"
