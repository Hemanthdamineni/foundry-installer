#!/usr/bin/env bash
# extract_phase.sh - Read TODO.md, find first incomplete phase.
# Skips phases marked (COMPLETE).
# Writes .state/current_phase.json

set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Find first incomplete phase header — one NOT marked COMPLETE
PHASE=$(grep -E '^## Phase [0-9]+:' "$ROOT_DIR/TODO.md" | grep -v 'COMPLETE' | head -1)
PHASE_ID=$(echo "$PHASE" | grep -oP 'Phase \K[0-9]+' || echo "")
PHASE_TITLE=$(echo "$PHASE" | grep -oP ': \K.*' || echo "")

if [[ -z "$PHASE_ID" ]]; then
  echo '{"phase_id": null, "phase_title": null, "status": "complete"}'
  exit 0
fi

echo "{\"phase_id\": \"P${PHASE_ID}\", \"phase_title\": \"${PHASE_TITLE}\", \"status\": \"active\"}" > "$ROOT_DIR/.state/current_phase.json"
echo "Phase: P${PHASE_ID} - ${PHASE_TITLE}"
