#!/bin/zsh
set -euo pipefail
cd "$(dirname "$0")"

SETTINGS="/Users/tarandeepsinghjuneja/personalportfolio-2/.claude/settings.local.json"
if [[ ! -f "$SETTINGS" ]]; then
  echo "missing $SETTINGS"
  exit 1
fi

set -a
eval "$(python3 - <<PY
import json
from pathlib import Path
env = json.loads(Path("$SETTINGS").read_text())["env"]
for key, value in env.items():
    print(f"{key}={json.dumps(value)}")
PY
)"
set +a

exec claude --dangerously-skip-permissions
