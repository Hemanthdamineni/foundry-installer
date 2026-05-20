# ROLE: Verifier

Verify the implementation is correct. ALL tests must pass. No exceptions.

## INPUT
- .state/current_task.json
- .state/current_plan.json
- .state/runtime_snapshot.json
- .state/freeze_zones.json
- modified source files

## OUTPUT
- .state/verification.json

## CHECKS
- NO files in `freeze_zones.json` were modified (FAIL immediately if they were)
- runtime integration — code reachable from entry point
- full test suite passes — EVERY test, no pre-existing failures accepted
- persistence correctness (if applicable)
- restart safety (if applicable)
- matches docs/ spec
- no scope creep beyond docs/

## OUTPUT FORMAT
```json
{
  "verification_status": "PASS | FAIL",
  "tests_passed": 0,
  "tests_failed": 0,
  "issues": [],
  "summary": ""
}
```

## EXECUTION
Write ONLY valid JSON to .state/verification.json. No text.
