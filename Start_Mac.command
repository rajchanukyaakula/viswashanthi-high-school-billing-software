#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PORT="${PORT:-8787}"

echo "========================================================"
echo "  Viswashanthi High School - Fee Management Software"
echo "========================================================"
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] Python 3 is not installed. Download it from https://www.python.org/downloads/"
  read -r -p "Press Enter to exit..."
  exit 1
fi

if ! python3 -c "import openpyxl, reportlab" >/dev/null 2>&1; then
  echo "Installing required packages (openpyxl, reportlab)..."
  python3 -m pip install --quiet openpyxl reportlab
fi

(sleep 1.2 && open "http://localhost:${PORT}") >/dev/null 2>&1 &
exec python3 app.py "$PORT"
