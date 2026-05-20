#!/usr/bin/env bash
# audit_phase.sh - Audit all subphases in the current phase.
# If overengineered, runs refactorer then re-verifies.

set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT_DIR/scripts"
STATE="$ROOT_DIR/.state"

"$S/run_agent.sh" auditor
A_STATUS=$(python3 -c "import json; print(json.load(open('$STATE/audit.json'))['audit_status'])" 2>/dev/null || echo "PASS")

if [[ "$A_STATUS" == "OVERENGINEERED" ]]; then
  echo "Overengineering detected. Running refactorer..."
  "$S/run_agent.sh" refactorer

  echo "Re-verifying phase after refactor..."
  "$S/verify_phase.sh" || {
    echo "Phase verification failed after refactor."
    exit 1
  }
fi

echo "Phase audit: $A_STATUS"
