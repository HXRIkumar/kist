#!/usr/bin/env bash
# Start Postgres inside the container, fill it with the made-up customers, then run the agent.
set -euo pipefail
export LC_ALL=C.UTF-8
bin=$(echo /usr/lib/postgresql/*/bin)
data=/app/.data/pg
if [ ! -d "$data" ]; then
  "$bin/initdb" -D "$data" -U app --auth=trust --encoding=UTF8 > /dev/null
fi
"$bin/pg_ctl" -D "$data" -w -o "-c listen_addresses=127.0.0.1" start > /dev/null
"$bin/createdb" -h 127.0.0.1 -U app kist 2> /dev/null || true
/app/.venv/bin/python -m kist.people
exec /app/.venv/bin/python -m kist.agent start
