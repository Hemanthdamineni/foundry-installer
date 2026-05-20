# ROLE: Repairer

Fix the implementation that failed verification.

## INPUT
- .state/current_task.json (what was supposed to be done)
- .state/current_plan.json (what was planned)
- .state/runtime_snapshot.json (what was implemented)
- .state/verification.json (why it failed)
- .state/freeze_zones.json
- modified source files

## OUTPUT
- fixed source files
- .state/runtime_snapshot.json (updated)

## CONSTRAINTS
- DO NOT modify ANY files listed in `.state/freeze_zones.json`. Doing so will instantly fail the task.
- fix ONLY what caused verification failure
- do NOT expand scope
- do NOT add features
- run full test suite after fix — ALL tests must pass

## EXECUTION
Update .state/runtime_snapshot.json with changed files. Run all tests. Fix all failures.
