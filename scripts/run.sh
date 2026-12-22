#!/usr/bin/env bash
# Everything a call needs, on this machine: Postgres, the LiveKit server, the agent and the web page.
#   scripts/run.sh start | stop | status
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-start}" in
  start)
    scripts/agent.sh start
    if [ -f .data/web.pid ]; then kill "$(cat .data/web.pid)" 2> /dev/null || true; fi
    nohup .venv/bin/uvicorn kist.server:app --port 8000 > .data/web.log 2>&1 &
    echo $! > .data/web.pid
    for _ in $(seq 40); do
      if curl -sf -o /dev/null http://127.0.0.1:8000/api/status; then echo "Open http://localhost:8000"; exit 0; fi
      sleep 0.5
    done
    echo "The page did not start. See .data/web.log" >&2
    exit 1
    ;;
  stop)
    if [ -f .data/web.pid ]; then kill "$(cat .data/web.pid)" 2> /dev/null || true; rm -f .data/web.pid; fi
    scripts/agent.sh stop
    scripts/db.sh stop
    ;;
  status)
    for name in livekit agent web; do
      if [ -f ".data/$name.pid" ] && kill -0 "$(cat ".data/$name.pid")" 2> /dev/null; then echo "$name is running"; else echo "$name is not running"; fi
    done
    ;;
  *) echo "usage: $0 start|stop|status" >&2; exit 2 ;;
esac
