#!/usr/bin/env bash
# The backend tests' Postgres (16; user/password/db: poultry / poultry / poultry_test).
#   bash scripts/test-db.sh start | stop | status | port
# Uses Docker when it's running, else a Homebrew postgresql@16. Port 5433 unless something else
# already holds it — then the next free one; the chosen port is kept in .test-db-port (not committed)
# and test-backend.sh reads it. Set TEST_DB_PORT to force one.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAME=poultry-test-pg
cmd="${1:-start}"

in_use() { nc -z localhost "$1" >/dev/null 2>&1; }
ours_port() { docker port $NAME 5432/tcp 2>/dev/null | head -1 | sed 's/.*://'; }
pick_port() {
  if [ -n "${TEST_DB_PORT:-}" ]; then echo "$TEST_DB_PORT"; return; fi
  local p; p="$(ours_port || true)"
  if [ -n "$p" ] && docker ps --format '{{.Names}}' | grep -qx $NAME; then echo "$p"; return; fi
  for p in 5433 5434 5435 5436 5437 5438 5439 5440; do in_use "$p" || { echo "$p"; return; }; done
  echo "No free port between 5433 and 5440 for the test Postgres." >&2; exit 1
}
PORT="$(cat "$ROOT/.test-db-port" 2>/dev/null || echo 5433)"
[ "$cmd" = port ] && { echo "$PORT"; exit 0; }

ready() { (command -v pg_isready >/dev/null && pg_isready -h localhost -p $PORT -q) \
          || (docker exec $NAME pg_isready -U poultry -q 2>/dev/null); }

if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  case "$cmd" in
    start)
      if ! docker ps --format '{{.Names}}' | grep -qx $NAME; then
        # Not running: start it if its port is still free, else make it again on a free port.
        old="$(ours_port || true)"
        if ! { [ -n "$old" ] && ! in_use "$old" && docker start $NAME >/dev/null 2>&1; }; then
          docker rm -f $NAME >/dev/null 2>&1 || true
          PORT="$(pick_port)"
          docker run -d --name $NAME -p "$PORT":5432 \
            -e POSTGRES_USER=poultry -e POSTGRES_PASSWORD=poultry -e POSTGRES_DB=poultry_test postgres:16 >/dev/null
        fi
      fi
      PORT="$(ours_port)"
      echo "$PORT" > "$ROOT/.test-db-port"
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
      [ -f "$ROOT/.test-db-port" ] || PORT="$(pick_port)"
      echo "$PORT" > "$ROOT/.test-db-port"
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
