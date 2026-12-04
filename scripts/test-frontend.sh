#!/usr/bin/env bash
# Frontend checks as CI runs them: lint (0 errors), unit tests, build.
set -euo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)/frontend"
npm run lint
npm test
npm run build
