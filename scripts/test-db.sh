#!/usr/bin/env bash
# The backend tests' Postgres (16, port 5433, user/password/db: poultry / poultry / poultry_test).
#   bash scripts/test-db.sh start | stop | status
# Uses Docker when it's running, else a Homebrew postgresql@16.
set -euo pipefail
NAME=poultry-test-pg
PORT=5433
cmd="${1:-start}"

ready() { (command -v pg_isready >/dev/null && pg_isready -h localhost -p $PORT -q) \
          || (docker exec $NAME pg_isready -U poultry -q 2>/dev/null); }

if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  case "$cmd" in
    start)
      if ! docker ps --format '{{.Names}}' | grep -qx $NAME; then
        docker start $NAME >/dev/null 2>&1 || docker run -d --name $NAME -p $PORT:5432 \
          -e POSTGRES_USER=poultry -e POSTGRES_PASSWORD=poultry -e POSTGRES_DB=poultry_test postgres:16 >/dev/null
      fi
      for _ in $(seq 1 30); do ready && break; sleep 1; done
      ready && echo "test Postgres up on localhost:$PORT" || { echo "test Postgres did not start"; exit 1; } ;;
    stop) docker stop $NAME >/dev/null && echo stopped ;;
    status) ready && echo up || echo down ;;
  esac
elif command -v brew >/dev/null; then
  PGBIN="$(brew --prefix postgresql@16 2>/dev/null)/bin"
  [ -x "$PGBIN/postgres" ] || { echo "Installing postgresql@16 with Homebrew"; brew install postgresql@16; PGBIN="$(brew --prefix postgresql@16)/bin"; }
  DATA="$HOME/.poultry-test-pg"
  case "$cmd" in
    start)
      if [ ! -d "$DATA" ]; then
        "$PGBIN/initdb" -D "$DATA" -U poultry --auth=trust >/dev/null
      fi
      ready || "$PGBIN/pg_ctl" -D "$DATA" -o "-p $PORT" -l "$DATA/log" start >/dev/null
      for _ in $(seq 1 30); do "$PGBIN/pg_isready" -h localhost -p $PORT -q && break; sleep 1; done
      "$PGBIN/psql" -h localhost -p $PORT -U poultry -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='poultry_test'" | grep -q 1 \
        || "$PGBIN/createdb" -h localhost -p $PORT -U poultry poultry_test
      echo "test Postgres up on localhost:$PORT" ;;
    stop) "$PGBIN/pg_ctl" -D "$DATA" stop ;;
    status) "$PGBIN/pg_isready" -h localhost -p $PORT && echo up || echo down ;;
  esac
else
  echo "Need Docker Desktop (running) or Homebrew for the test Postgres."; exit 1
fi
