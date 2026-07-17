# FILE: runtime/budget-and-resource-control.md

# Budget and Resource Control

MVP budget control is minimal and exists to prevent unbounded execution.

## Required

- hard retry ceiling;
- phase/task stalled or terminal result on exhaustion;
- no infinite ToolExecutor retry;
- no auto-retry for deterministic validation failures;
- retry state persisted or reconstructable from rejection history.

## Deferred

Token-accurate accounting, debate budgets, workflow-specific budgets, cost
optimization, provider-aware routing, and dashboards are post-MVP.

Budget modules may exist, but MVP readiness depends on bounded retry behavior in
the authoritative submit path.

---


# FILE: runtime/determinism-and-replay.md

# Determinism and Replay

MVP requires deterministic execution semantics, not advanced deterministic
replay.

## MVP Determinism

Determinism means:

- one feature FSM;
- one submit pipeline;
- one ordered validation path;
- one SQLite task authority;
- one latest-checkpoint recovery path;
- bounded retries;
- explicit failure instead of silent fallback.

## Not MVP Replay

The following are deferred:

- reconstructing historical model/tool output streams;
- replaying trace logs into equivalent runtime state;
- versioned checkpoint chain selection;
- prompt registry rollback;
- workspace/git state replay;
- regression comparison between historical runs.

Existing replay or enhanced checkpoint files are not operational MVP guarantees
until they are wired into runtime and covered by integration tests.

## MVP Validation

The required determinism tests are operational:

1. same accepted input advances the same phase;
2. invalid phase transition is rejected;
3. ToolGate order is lint, types, tests;
4. rejected gate result does not write accepted checkpoint;
5. restart/resume returns latest accepted phase;
6. SQLite/checkpoint mismatch is explicit failure.

---


# FILE: runtime/state-and-persistence.md

# Runtime and State Management

> MVP state contract. SQLite is the task authority; latest checkpoint is the
> recovery snapshot.

## MVP State Authority

| State | Authority |
|---|---|
| task status | SQLite |
| current phase | SQLite |
| phase history | SQLite |
| accepted checkpoint snapshot | latest checkpoint file |
| recovery reconciliation | SQLite + latest checkpoint |

`StateManager` JSON files and `EnhancedCheckpointManager` version chains exist
as scaffolds/reference systems. They are not MVP task authority.

## Write Path

Accepted transition:

```
submit_output
  -> append accepted PhaseRecord
  -> update task.current_phase
  -> WriteQueue task update
  -> WriteQueue phase_output create
  -> WriteQueue checkpoint create
```

Rejected submission:

```
submit_output
  -> append rejected PhaseRecord
  -> keep task.current_phase unchanged
  -> WriteQueue task update
  -> WriteQueue phase_output create(status=rejected)
  -> no accepted checkpoint
```

## Checkpoint Contract

For MVP, write one latest checkpoint after each accepted transition. It must
contain enough data to restore the latest accepted state:

- task id;
- current phase after transition;
- accepted/rejected history as persisted on task;
- iteration/retry metadata needed for recovery;
- timestamp.

Versioned checkpoint chains, named restore points, rollback targets, and replay
sequences are post-MVP.

## Recovery Contract

Normal reads use SQLite. Recovery uses latest checkpoint only when:

- recovery is explicitly requested;
- startup/status detects missing task state with existing checkpoint;
- implementation detects a recoverable SQLite/checkpoint inconsistency.

If SQLite and checkpoint disagree, the runtime must report an explicit recovery
error or repair result. It must not silently choose divergent state.

## Atomicity

SQLite writes use transactions. Checkpoint writes use atomic temp-file rename.
The runtime must not report an accepted transition until the required writes are
complete or a write failure is returned.

---


