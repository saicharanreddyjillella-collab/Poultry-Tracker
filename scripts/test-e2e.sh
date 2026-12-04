#!/usr/bin/env bash
# Browser tests (Playwright). Starts its own backend (throwaway SQLite, seeded by seed_e2e) and
# frontend. One worker: the tests share one database.
#   bash scripts/test-e2e.sh                         # all
#   bash scripts/test-e2e.sh e2e/layer-stock.spec.js # one file
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/frontend"
E2E_PYTHON="$ROOT/backend/venv/bin/python" npx playwright test --reporter=line "$@"
