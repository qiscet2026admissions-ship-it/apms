#!/bin/sh
# Project-local PostgreSQL for development: no system service, no root, Unix socket only.
#   scripts/devdb.sh init|start|stop|status|move-from-sqlite
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)/var/pg"
DATA="$ROOT/data"
PORT=5433
BIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
[ -x "$BIN/pg_ctl" ] || { echo "PostgreSQL is not installed: sudo apt install --no-install-recommends postgresql-18"; exit 1; }

case "$1" in
init)
  [ -f "$DATA/PG_VERSION" ] && { echo "Already initialised in $DATA"; exit 0; }
  mkdir -p "$ROOT"
  "$BIN/initdb" -D "$DATA" -U apms --auth=trust --encoding=UTF8 --locale=C.UTF-8 >/dev/null
  cat >> "$DATA/postgresql.conf" <<CONF
# Small development footprint
listen_addresses = ''
unix_socket_directories = '$ROOT'
port = $PORT
max_connections = 20
shared_buffers = 32MB
work_mem = 4MB
maintenance_work_mem = 32MB
effective_cache_size = 256MB
wal_level = minimal
max_wal_senders = 0
max_wal_size = 256MB
fsync = off
synchronous_commit = off
full_page_writes = off
autovacuum_max_workers = 1
log_min_messages = warning
CONF
  "$0" start
  "$BIN/createdb" -h "$ROOT" -p $PORT -U apms apms
  echo "Created database apms (socket $ROOT, port $PORT)."
  ;;
start)
  "$BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || "$BIN/pg_ctl" -D "$DATA" -l "$ROOT/server.log" -w start >/dev/null
  echo "PostgreSQL running (socket $ROOT)."
  ;;
stop)
  "$BIN/pg_ctl" -D "$DATA" -m fast stop >/dev/null && echo "PostgreSQL stopped."
  ;;
status)
  "$BIN/pg_ctl" -D "$DATA" status
  ;;
move-from-sqlite)
  "$0" start
  DUMP="$ROOT/from-sqlite.json"
  DATABASE_URL=sqlite:///var/dev.sqlite3 .venv/bin/python manage.py dumpdata --natural-foreign --natural-primary \
    -e contenttypes -e auth.permission -e sessions -e admin.logentry --indent 0 -o "$DUMP"
  .venv/bin/python manage.py migrate --verbosity 0
  .venv/bin/python manage.py loaddata "$DUMP"
  echo "Copied var/dev.sqlite3 into PostgreSQL. The SQLite file is left as it was."
  ;;
*)
  echo "usage: $0 init|start|stop|status|move-from-sqlite"; exit 2
  ;;
esac
