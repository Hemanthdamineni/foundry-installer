# FILE: orchestration/debate-and-consensus.md

# Debate and Consensus

Debate and consensus are not MVP runtime requirements.

If existing judge/debate code remains in the path, it must be bounded, optional,
and subordinate to deterministic validation:

- schema validation runs first;
- ToolGate remains authoritative for Coding/Testing;
- debate failure policy is explicit;
- debate cannot advance phase directly;
- debate cannot bypass rejected ToolGate results.

Mandatory multi-agent debate, adaptive agent selection, confidence analytics,
and consensus optimization are deferred.

---


# FILE: orchestration/lifecycle-and-phases.md

# Lifecycle and Phases

MVP lifecycle is intentionally simple and operational.

## Lifecycle

1. `sdlc_create_task` creates a feature task in SQLite.
2. Runtime starts in `Chatting`.
3. User/model submits output through `submit_output`.
4. Submit validates the current phase and decides accept/reject.
5. Accepted output advances through the feature FSM.
6. Accepted transition writes phase history and latest checkpoint metadata.
7. `Done` marks the task complete.
8. `sdlc_resume_task(task_id)` can explicitly reconcile/restore latest accepted
   checkpoint state.

## Feature Phases

```text
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
```

`Review -> Coding` remains the only MVP back edge.

The existing `Chatting -> Done` graph edge must not operate as a normal shortcut
for feature work. It must be disabled or guarded by an explicit
early-completion decision with persisted reason and tests.

## Code-Phase Gate

Coding and Testing cannot advance unless:

1. ToolExecutor runs lint, types, and tests;
2. ToolGate evaluates the normalized results in order;
3. all required gates pass.

Coverage, security, benchmarks, replanning, rollback, and multi-level recovery
are post-MVP.

## Failure Outcomes

| Failure | MVP behavior |
|---|---|
| phase mismatch | reject submission |
| schema failure | reject submission |
| judge rejection | reject submission |
| ToolGate failure | reject submission; do not checkpoint accepted state |
| transient ToolExecutor failure | bounded retry |
| retry exhaustion | explicit failure or stalled task |
| checkpoint mismatch/corruption | explicit recovery failure |

---


# FILE: orchestration/recovery-and-retries.md

# Recovery and Retries

This document is MVP-scoped. Foundry does not implement five-level escalation,
structural replanning, advanced replay, or rollback for MVP.

## MVP Recovery Goal

Recovery must prove one concrete property:

> After an accepted phase transition, the runtime can restart or explicitly
> resume from the latest accepted persisted state without inventing progress or
> silently corrupting task authority.

SQLite remains task authority. Checkpoints are recovery inputs.

## Recovery Trigger

MVP recovery is explicit:

```text
sdlc_resume_task(task_id)
```

Normal status and next-action reads use SQLite. Resume may compare SQLite with
the latest checkpoint and restore only when the state is compatible or missing
in a way the implementation can prove safe.

If `sdlc_resume_task` does not yet exist, adding that minimal MCP tool is an MVP
integration requirement. It is not a new subsystem; it is the public entrypoint
for the existing checkpoint/recovery contract.

## Latest Checkpoint Rules

- accepted submissions write a latest checkpoint after validation passes;
- rejected submissions do not write accepted checkpoints;
- missing checkpoint returns explicit not-recoverable result;
- corrupt checkpoint returns explicit recovery failure;
- SQLite/checkpoint disagreement is reported, not silently overwritten;
- versioned checkpoint chains are deferred.

## Retry Policy

Retries are bounded and narrow.

Retryable:

- ToolExecutor timeout;
- adapter process interruption;
- temporary unavailable tool process;
- transient write queue or SQLite busy failure where transaction did not commit.

Terminal for the current submission:

- schema failure;
- phase mismatch;
- FSM transition rejection;
- judge/debate rejection;
- lint/type/test failure;
- missing required MVP adapter;
- checkpoint corruption;
- SQLite/checkpoint mismatch;
- budget exhaustion.

Terminal failures require new user/model output or explicit operator action.
They must not be auto-retried into acceptance.

## Runtime Invariants

- Retry counters are persisted or reconstructable from persisted rejection
  history.
- Retry exhaustion marks the task stalled or returns an explicit failure.
- Retry never bypasses ToolGate.
- Recovery never advances beyond the latest accepted phase.
- Recovery does not run git rollback, deterministic replay, structural replan,
  or workspace snapshot restoration.

## Validation Requirements

Minimum tests:

- accepted phase writes checkpoint metadata;
- rejected ToolGate result does not write accepted checkpoint;
- restart after checkpoint returns the last accepted phase;
- explicit resume succeeds with compatible latest checkpoint;
- missing/corrupt checkpoint returns explicit failure;
- SQLite/checkpoint mismatch does not silently overwrite either side;
- transient ToolExecutor failure retries up to the ceiling;
- lint/type/test failure is not retried as transient.

---


