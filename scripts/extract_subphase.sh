#!/usr/bin/env bash
# extract_subphase.sh - Read current phase, find next subphase with incomplete tasks.
# Generates task queue in .queue/<phase_id>/<task_id>.json
# Writes .state/current_subphase.json

set -euo pipefail
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PHASE_FILE="$ROOT_DIR/.state/current_phase.json"

PHASE_ID=$(python3 -c "import json; print(json.load(open('$PHASE_FILE'))['phase_id'])" 2>/dev/null || echo "")

if [[ -z "$PHASE_ID" ]]; then
  echo '{"subphase_id": null, "subphase_title": null, "status": "no_phase"}'
  exit 0
fi

# Find first subphase with unchecked items
FULL_ID=""
SUBPHASE_TITLE=""

while IFS= read -r line; do
  CANDIDATE_ID=$(echo "$line" | grep -oP "${PHASE_ID}-\K[0-9]+" || echo "")
  CANDIDATE_TITLE=$(echo "$line" | grep -oP ': \K.*' || echo "")
  [[ -z "$CANDIDATE_ID" ]] && continue

  # Write Python check script to temp file
  cat > /tmp/_check_subphase.py << PYEOF
import re
todo = open("$ROOT_DIR/TODO.md").read()
phase_id = "$PHASE_ID"
candidate_id = "$CANDIDATE_ID"
pattern = rf'^### {phase_id}-{candidate_id}:.*?(?=^### |\Z)'
match = re.search(pattern, todo, re.MULTILINE | re.DOTALL)
if match:
    block = match.group(0)
    tasks = re.findall(r'^- \[ \] (.+)', block, re.MULTILINE)
    print(len(tasks))
else:
    print(0)
PYEOF

  COUNT=$(python3 /tmp/_check_subphase.py)
  if [[ "$COUNT" -gt 0 ]]; then
    FULL_ID="${PHASE_ID}-${CANDIDATE_ID}"
    SUBPHASE_TITLE="$CANDIDATE_TITLE"
    break
  fi
done < <(grep -E "^### ${PHASE_ID}-[0-9]+:" "$ROOT_DIR/TODO.md")

rm -f /tmp/_check_subphase.py

if [[ -z "$FULL_ID" ]]; then
  echo '{"subphase_id": null, "subphase_title": null, "status": "no_subphase"}'
  exit 0
fi

QUEUE_DIR="$ROOT_DIR/.queue/$FULL_ID"
mkdir -p "$QUEUE_DIR"

# Extract unchecked tasks into queue
cat > /tmp/_extract_tasks.py << PYEOF
import re, json
todo = open("$ROOT_DIR/TODO.md").read()
full_id = "$FULL_ID"
queue_dir = "$QUEUE_DIR"

pattern = rf'^### {full_id}:.*?(?=^### |\Z)'
match = re.search(pattern, todo, re.MULTILINE | re.DOTALL)
if not match:
    exit(0)

block = match.group(0)
tasks = re.findall(r'^- \[ \] (.+)', block, re.MULTILINE)

for i, task in enumerate(tasks):
    task_id = f'{full_id}-{i+1:03d}'
    task_file = f'{queue_dir}/{i+1:03d}.json'
    with open(task_file, 'w') as f:
        json.dump({"task_id": task_id, "title": task.strip(), "status": "pending"}, f, indent=2)
    print(f'{task_id} - {task.strip()}')
PYEOF

python3 /tmp/_extract_tasks.py
rm -f /tmp/_extract_tasks.py

echo "{\"subphase_id\": \"${FULL_ID}\", \"subphase_title\": \"${SUBPHASE_TITLE}\", \"status\": \"active\", \"queue\": \"$QUEUE_DIR\"}" > "$ROOT_DIR/.state/current_subphase.json"
echo "Subphase: ${FULL_ID} - ${SUBPHASE_TITLE}"
