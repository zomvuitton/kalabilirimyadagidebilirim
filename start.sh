#!/usr/bin/env bash
# Tek komutla API (8000) + arayüz (3000). Durdurmak için Ctrl+C.
set -euo pipefail
cd "$(dirname "$0")"

command -v ffmpeg >/dev/null || { echo "ffmpeg gerekli: brew install ffmpeg"; exit 1; }
command -v uv >/dev/null || { echo "uv gerekli: brew install uv"; exit 1; }
[ -f .env ] || cp .env.example .env
uv sync -q
[ -d frontend/node_modules ] || (cd frontend && npm install --silent)

uv run uvicorn app.main:app --port 8000 &
API_PID=$!
(cd frontend && npx next dev --port 3000) &
WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null' EXIT INT TERM

for _ in $(seq 1 60); do curl -sf localhost:3000 >/dev/null && break; sleep 1; done
echo ""
echo "  Arayüz: http://localhost:3000"
echo "  API:    http://localhost:8000/docs"
command -v open >/dev/null && open http://localhost:3000
wait
