#!/usr/bin/env bash
# A private Postgres for this project, in .data/pg on port 5544. No Docker, and no other database is touched.
#   scripts/db.sh start | stop | reset
set -euo pipefail
export LC_ALL=C  # Postgres on a Mac refuses to start without a locale
cd "$(dirname "$0")/.."
data="$PWD/.data/pg"
port=5544

bin=""
for dir in "$(dirname "$(command -v pg_ctl 2>/dev/null || echo /none/pg_ctl)")" \
  /opt/homebrew/opt/postgresql@17/bin /usr/local/opt/postgresql@17/bin /usr/lib/postgresql/*/bin; do
  if [ -x "$dir/pg_ctl" ]; then bin=$dir; break; fi
done
if [ -z "$bin" ]; then
  echo "Postgres is not installed. On a Mac: brew install postgresql@17. Or set KIST_DATABASE_URL to one you have." >&2
  exit 1
fi

start() {
  if [ ! -d "$data" ]; then
    mkdir -p "$(dirname "$data")"
    "$bin/initdb" -D "$data" -U kist --auth=trust --encoding=UTF8 --locale=C > /dev/null
  fi
  if ! "$bin/pg_ctl" -D "$data" status > /dev/null 2>&1; then
    "$bin/pg_ctl" -D "$data" -w -l .data/pg.log -o "-p $port -c listen_addresses=127.0.0.1 -k /tmp" start > /dev/null
  fi
  for name in kist kist_test; do
    "$bin/createdb" -h 127.0.0.1 -p $port -U kist $name 2> /dev/null || true
  done
  echo "Postgres is on 127.0.0.1:$port"
}

case "${1:-start}" in
  start) start ;;
  stop) "$bin/pg_ctl" -D "$data" -m fast stop ;;
  reset) "$bin/pg_ctl" -D "$data" -m fast stop > /dev/null 2>&1 || true; rm -rf "$data"; start ;;
  *) echo "usage: $0 start|stop|reset" >&2; exit 2 ;;
esac
