#!/usr/bin/env bash
# Everything CI checks, on the branch checked out in this folder.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
bash "$ROOT/scripts/test-backend.sh"
bash "$ROOT/scripts/test-frontend.sh"
bash "$ROOT/scripts/test-e2e.sh"
echo; echo "All checks passed on $(git -C "$ROOT" branch --show-current)."
