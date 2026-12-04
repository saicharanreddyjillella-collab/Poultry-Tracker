#!/usr/bin/env bash
# Backend checks as CI runs them: system check, migrations in sync, pytest.
#   bash scripts/test-backend.sh                       # everything
#   bash scripts/test-backend.sh layer_farm/tests/test_layer.py -k sale   # just some tests
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
bash "$ROOT/scripts/test-db.sh" start >/dev/null
PORT="$(bash "$ROOT/scripts/test-db.sh" port)"
cd "$ROOT/backend"
export DEBUG=True SECRET_KEY=local-test-key DATABASE_URL=postgres://poultry:poultry@localhost:$PORT/poultry_test
PY=venv/bin/python
if [ $# -eq 0 ]; then
  $PY manage.py check
  $PY manage.py makemigrations --check --dry-run
fi
$PY -m pytest -q -rfE -p no:cacheprovider --create-db "$@"
