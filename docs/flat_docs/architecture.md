# FILE: architecture/design-philosophy.md

# Design Philosophy

Foundry's implementation philosophy is now deliberately narrow:

> Build one deterministic, recoverable feature workflow before investing in any
> wider autonomy.

## Principles

1. Runtime wiring beats module inventory.
2. SQLite is the MVP task authority.
3. `submit_output` is the only accepted phase-mutation path.
4. Validation happens before phase advancement.
5. Tool execution is governed through ToolExecutor and ToolGate.
6. Checkpoints are recovery inputs, not a second state authority.
7. Deferred systems must not become hidden MVP dependencies.

## Deliberate Non-Goals

MVP does not include:

- multi-agent swarms or team coordination;
- distributed execution;
- vector memory;
- advanced replay;
- git rollback;
- dashboards and analytics;
- enterprise integrations;
- autonomous controller modes.

Existing files for these ideas are treated as scaffolded, conceptual, or
deferred until they are initialized by runtime, called by the authoritative path,
and covered by integration tests.

## Architecture Constraint

The runtime shape remains:

```text
User Workflows
  -> Orchestration Runtime
  -> Execution Runtime
  -> Tool Gateway
  -> MCP Ecosystem
```

Do not split this into additional orchestration layers before MVP completion.

---


# FILE: architecture/execution-model.md

# Execution Model

> MVP execution model for one deterministic feature workflow.

## Principle

Foundry executes a finite phase workflow. It is not an open-ended agent loop and
not a distributed or multi-agent runtime for MVP.

## Feature FSM

```
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
                         ^                 |
                         +-- Review -> Coding
```

The existing graph also contains `Chatting -> Done`. For MVP this shortcut must
be governed explicitly: either reject it in `submit_output` for normal feature
tasks or treat it as an explicit early-completion path with deterministic
validation. It must not bypass validation by accident.

## Submit Pipeline

```
1. Load task from SQLite.
2. Reject missing/done/cancelled/stalled task.
3. Reject phase mismatch.
4. Check minimal budget/retry ceiling.
5. Resolve next phase through OrchestratorFSM.
6. Run schema validation.
7. Run optional bounded judge.
8. For Coding/Testing, run ToolExecutor validation commands.
9. Evaluate ToolGate.
10. Persist rejection or accepted transition.
11. Write checkpoint only after accepted transition.
12. Return structured result.
```

## Validation Order

Deterministic checks precede probabilistic checks. Tool validation is
authoritative for code phases.

| Stage | Authority |
|---|---|
| Phase/status guard | `submit_output` |
| FSM target | `OrchestratorFSM` |
| Schema | `schema_checks` |
| Judge | `JudgeEngine`, optional/bounded |
| Tool execution | `ToolExecutor` |
| Tool accept/reject | `ToolGate` |
| Persistence | `WriteQueue` + SQLite |
| Recovery snapshot | latest checkpoint |

## Retry and Recovery

MVP retry is bounded and simple:

- retry transient ToolExecutor or model/runtime failures;
- do not retry schema failures;
- do not retry real lint/type/test failures as runtime failures;
- persist retry count and last failure reason;
- stall or return terminal non-advancing failure on exhaustion.

Five-level recovery, replanning, rollback, and replay are post-MVP.

---


# FILE: architecture/subsystem-boundaries.md

# Subsystem Boundaries

This document defines MVP ownership boundaries. It intentionally removes older
claims that treated scaffolded modules as operational subsystems.

## Boundary Map

| Layer | Owns | Must not own |
|---|---|---|
| User Workflows | user-visible task creation/status/submit/resume tools | internal phase mutation rules |
| Orchestration Runtime | feature FSM, current phase, transition decision, retry ceiling | shell command execution |
| Execution Runtime | submit pipeline, persistence calls, checkpoint calls, validation sequencing | independent workflow strategy |
| Tool Gateway | ToolExecutor command execution, ToolGate result evaluation | phase advancement |
| MCP Ecosystem | external tool surface exposed to clients | state authority |

## Runtime Authority

| Authority | MVP owner |
|---|---|
| Task state | SQLite via `SqliteStore` |
| Phase transition | `submit_output` pipeline |
| Code validation command execution | ToolExecutor |
| Code validation accept/reject | ToolGate |
| Latest recovery snapshot | CheckpointManager + SQLite metadata |
| Resume entrypoint | minimal `sdlc_resume_task(task_id)` |

## Deferred Boundaries

These modules/concepts may exist, but are not MVP runtime authorities:

- `EnhancedCheckpointManager`;
- `RollbackManager`;
- `ReplayEngine`;
- `StateManager` JSON state authority;
- debate/team coordination;
- dashboard/metrics engines;
- memory/vector retrieval;
- security/coverage/benchmark gates beyond the MVP lint/type/test path.

Do not wire them before the single operational feature loop is complete.

---


# FILE: architecture/system-architecture.md

# System Architecture

> MVP-aligned architecture reference. `planning/` remains the implementation
> source of truth.

## Runtime Layers

```
User Workflows
  -> Orchestration Runtime
  -> Execution Runtime
  -> Tool Gateway
  -> MCP Ecosystem
```

## MVP Runtime Path

```
sdlc_create_task
  -> sdlc_get_next_action
  -> sdlc_submit_output
  -> schema validation
  -> optional judge
  -> ToolExecutor
  -> ToolGate
  -> OrchestratorFSM transition
  -> SQLite task/history write
  -> latest checkpoint write
  -> restore/resume when needed
```

## Operational Status

| System | MVP Status |
|---|---|
| Feature phase graph | operationally integrated |
| Task CRUD | operationally integrated |
| SQLite store | operationally integrated |
| WriteQueue | operationally integrated |
| Submit FSM transition | operationally integrated |
| Schema checks | partially wired |
| Judge | partially wired |
| ToolExecutor | scaffolded; must be wired |
| ToolGate | scaffolded; must be wired |
| Latest checkpoint | partially wired; restore/resume missing |
| Bounded retry | scaffolded/minimal; must be implemented |
| Recovery | scaffolded; latest-checkpoint recovery missing |

## Deferred Systems

These remain outside MVP even if files exist:

- enhanced checkpoint chains;
- git rollback;
- deterministic replay;
- dashboard/analytics;
- advanced memory;
- team coordination;
- autonomous controllers;
- non-feature workflows;
- enterprise integrations.

## Ownership

| Layer | Responsibility |
|---|---|
| Orchestration Runtime | Phase sequencing, validation order, accept/reject outcome |
| Execution Runtime | MCP handlers, ToolExecutor, ToolGate, persistence, checkpoint/resume |
| Tool Gateway | Governed validation command execution |
| MCP Ecosystem | External tool access through governed calls |

## Non-Negotiable Invariants

- `submit_output` is the only phase-transition authority.
- SQLite is normal task authority.
- Checkpoint is recovery snapshot authority only.
- Coding and Testing require ToolGate approval.
- Rejected submissions do not advance phase.
- Retry ceilings are hard.
- Feature is the only MVP workflow.

---


