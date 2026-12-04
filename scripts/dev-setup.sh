#!/usr/bin/env bash
# One-time (and safe to re-run) set-up for running the tests on this computer — the same checks
# CI runs. Needs: Python 3.11+, Node 20+, and Docker Desktop (for the test Postgres) or Homebrew.
#
#   bash scripts/dev-setup.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

say "1/5  Python environment (backend/venv)"
PY="$(command -v python3.12 || command -v python3.11 || command -v python3)"
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ needed"' 
[ -d backend/venv ] || "$PY" -m venv backend/venv
backend/venv/bin/pip install -q --upgrade pip
backend/venv/bin/pip install -q -r backend/requirements.txt -r backend/requirements-dev.txt

say "2/5  Frontend packages"
(cd frontend && npm ci --no-audit --no-fund)

say "3/5  Browser for the browser tests (Chromium)"
(cd frontend && npx playwright install chromium)

say "4/5  Test database (Postgres 16 on port 5433, user/password poultry)"
bash scripts/test-db.sh start

say "5/5  A second folder for release/layer (so both branches can be tested side by side)"
if [ ! -d "$ROOT/../Poultry-Tracker-layer" ]; then
  git worktree add "$ROOT/../Poultry-Tracker-layer" release/layer 2>/dev/null \
    || echo "   (skipped: release/layer is checked out here — switch this folder to main first)"
fi
if [ -d "$ROOT/../Poultry-Tracker-layer" ] && [ ! -e "$ROOT/../Poultry-Tracker-layer/frontend/node_modules" ]; then
  ln -s "$ROOT/frontend/node_modules" "$ROOT/../Poultry-Tracker-layer/frontend/node_modules"
  ln -s "$ROOT/backend/venv" "$ROOT/../Poultry-Tracker-layer/backend/venv"
fi

say "Done. Try:  bash scripts/check-all.sh"
