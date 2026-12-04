#!/usr/bin/env bash
# Carry commits from main to release/layer (the Layer-only build) in the second folder that
# scripts/dev-setup.sh made (../Poultry-Tracker-layer).
#   bash scripts/carry-to-layer.sh <commit> [<commit> ...]
# Files that release/layer doesn't have (Chicken Center, Feeds-only pages) are dropped from the
# pick automatically. Anything else that conflicts (usually frontend/src/App.jsx, config/settings.py
# or config/urls.py, which differ on release) is listed for you to resolve, then:
#   git -C ../Poultry-Tracker-layer add <files> && git -C ../Poultry-Tracker-layer cherry-pick --continue
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LAYER="$ROOT/../Poultry-Tracker-layer"
[ -d "$LAYER" ] || { echo "No $LAYER — run scripts/dev-setup.sh"; exit 1; }
[ $# -ge 1 ] || { echo "usage: $0 <commit> [<commit> ...]"; exit 1; }
cd "$LAYER"
[ "$(git branch --show-current)" = "release/layer" ] || { echo "$LAYER is not on release/layer"; exit 1; }
for c in "$@"; do
  if git cherry-pick "$c" >/dev/null 2>&1; then
    echo "picked $(git log --oneline -1)"
    continue
  fi
  # Deleted on release, changed on main: not part of the Layer build.
  gone=$(git status --porcelain | awk '$1=="DU"{print $2}')
  [ -n "$gone" ] && echo "$gone" | xargs git rm -q && echo "dropped (not on release): $(echo $gone | tr '\n' ' ')"
  left=$(git status --porcelain | awk '$1 ~ /^(UU|AA|DD|AU|UA|UD)$/ {print $2}')
  if [ -n "$left" ]; then
    echo "Resolve by hand, then 'git add' them and 'git cherry-pick --continue':"; echo "$left"; exit 2
  fi
  GIT_EDITOR=true git cherry-pick --continue >/dev/null
  echo "picked $(git log --oneline -1)"
done
