#!/usr/bin/env bash
# Start everything a call needs on this machine: Postgres, the LiveKit server and the agent. Logs go to .data.
#   scripts/agent.sh start | stop
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .data

stop() {
  for name in agent livekit; do
    if [ -f ".data/$name.pid" ]; then
      pid=$(cat ".data/$name.pid")
      kill "$pid" 2> /dev/null || true
      for _ in $(seq 50); do kill -0 "$pid" 2> /dev/null || break; sleep 0.2; done
      kill -9 "$pid" 2> /dev/null || true
      rm -f ".data/$name.pid"
    fi
  done
}

case "${1:-start}" in
  stop) stop ;;
  start)
    stop
    scripts/db.sh start
    nohup livekit-server --dev --bind 127.0.0.1 > .data/livekit.log 2>&1 &
    echo $! > .data/livekit.pid
    nohup .venv/bin/python -m kist.agent start > .data/agent.log 2>&1 &
    echo $! > .data/agent.pid
    for _ in $(seq 160); do
      if grep -q "registered worker" .data/agent.log; then echo "The agent is ready"; exit 0; fi
      sleep 0.5
    done
    echo "The agent did not start. See .data/agent.log" >&2
    exit 1
    ;;
  *) echo "usage: $0 start|stop" >&2; exit 2 ;;
esac
