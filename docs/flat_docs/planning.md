# FILE: planning/DEPENDENCY-GRAPH.md

# Dependency Graph and Technical Debt

> Runtime integration dependency graph. This replaces the previous
> module-existence graph with the order required to make one operational
> deterministic execution loop.

## 1. Correct Dependency Principle

Dependencies are ordered by runtime execution, not package structure.

The critical path is:

```
Feature task
  -> SQLite task authority
  -> submit_output
  -> FSM transition resolution
  -> deterministic validation
  -> ToolExecutor
  -> ToolGate
  -> accepted/rejected phase record
  -> checkpoint
  -> recovery/resume
```

Anything outside this chain is deferred unless it removes a blocker in the
chain.

## 2. MVP Dependency Graph

### Layer 0: Foundational Runtime Truth

```
PhaseGraph
SchemaChecks
StoreBackend
SqliteStore
WriteQueue
CheckpointManager (latest checkpoint only)
```

These must remain small and deterministic.

### Layer 1: Submit Authority

```
OrchestratorFSM -> PhaseGraph
ExecutionPolicy -> Task.budget / iteration limits
submit_output -> SqliteStore, OrchestratorFSM, SchemaChecks, WriteQueue
```

This layer decides whether a phase may advance.

### Layer 2: Authoritative Validation

```
ToolAdapter subset -> ToolExecutor -> ToolGate -> submit_output
JudgeEngine -> SchemaChecks + LLMProvider -> submit_output
```

MVP requires ToolExecutor and ToolGate before accepting Coding/Testing.
Judge remains secondary to deterministic/tool validation.

### Layer 3: Persistence and Recovery

```
submit_output -> WriteQueue -> SqliteStore
submit_output -> WriteQueue -> CheckpointManager
recovery/resume -> SqliteStore + CheckpointManager
bounded retry -> persisted task metadata
sdlc_resume_task -> SqliteStore + CheckpointManager
```

Recovery must use persisted runtime state. In-memory counters are insufficient.

### Layer 4: Post-MVP Systems

```
EnhancedCheckpointManager
RollbackManager
ReplayEngine
MemoryStore
Dashboard
TeamCoordinator
AutonomousController
Non-feature workflow graphs
Enterprise integrations
```

These are not dependencies for MVP and must not block it.

## 3. Corrected Blocking Dependencies

| Blocker | Blocks | Required Before |
|---|---|---|
| ToolExecutor not initialized in app lifespan | Governed validation execution | ToolGate enforcement |
| ToolGate not called by submit flow | Authoritative code validation | MVP end-to-end feature workflow |
| Required adapters not registered | lint/type/test gate execution | ToolGate enforcement |
| Rejected attempts not fully persisted | retry/recovery correctness | Bounded retry |
| Checkpoint restore/resume absent | crash recovery | MVP reliability gate |
| Retry counters not persisted | deterministic recovery after restart | Bounded retry |
| Non-feature modes accepted without graph selection | capability truth | MVP release |
| `Chatting -> Done` unguarded | feature workflow can skip critical phases | Submit pipeline hardening |
| ToolExecutor payload unspecified | adapters diverge at integration time | ToolExecutor wiring |
| Mypy skip policy ambiguous | types gate can silently pass | ToolGate enforcement |

## 4. Corrected Technical Debt

### P0: Blocks MVP Runtime Loop

| Debt | Current Reality | Fix |
|---|---|---|
| Submit pipeline is implicit and incomplete | Phase advances before any tool validation | Stage submit flow and insert ToolGate before advancement |
| ToolExecutor is scaffolded | Not constructed or used by app | Initialize in lifespan and use for gate commands |
| ToolGate is scaffolded | Evaluates provided results only | Feed it ToolExecutor results in submit flow |
| Restore/resume missing | Checkpoints are written but not recovery authority | Add latest checkpoint restore/resume |
| Retry state in-memory/nonexistent in submit path | Restart loses failure context | Persist retry count and last failure on task |
| Workflow mode mismatch | Modes accepted but feature graph always loaded | Reject or defer non-feature modes |

### P1: Required After MVP Loop Works

| Debt | Current Reality | Fix |
|---|---|---|
| Judge fail-open hardcoded behavior | Model outages can pass silently | Make policy explicit and test both modes |
| BudgetController not on submit path | Resource counters are not authoritative | Either wire minimal counters or remove from MVP claims |
| Trace coverage partial | Spans exist but not full stage-level observability | Add stage-level spans after pipeline is stable |
| Adapter healthchecks not authoritative | Unhealthy tools discovered late | Healthcheck required adapters at startup |

### P2: Deferred Complexity

| Debt | Current Reality | Decision |
|---|---|---|
| Enhanced checkpoint chains | File exists, not live runtime authority | Defer |
| RollbackManager | In-memory planner, no git/checkpoint restore | Defer |
| ReplayEngine | Trace/checkpoint reader, not deterministic replay | Defer |
| Memory injection | Storage tools exist, not phase context authority | Defer |
| Dashboard | Aggregator exists, not needed for correctness | Defer |
| TeamCoordinator | Parallel coordination concept unused | Defer |
| AutonomousController | Watchdog concept unused | Defer |

## 5. Runtime Integration Order

Implement in this order:

1. Make `submit_output` stage ordering explicit and tested.
2. Add deterministic schema validation as an explicit pre-judge stage.
3. Initialize ToolExecutor with MVP adapters.
4. Initialize ToolGate with MVP gate order.
5. Call ToolExecutor + ToolGate from submit flow for Coding/Testing.
6. Enforce ToolExecutor payload shape and ToolResult-to-GateResult mapping.
7. Fail/unsupported missing required MVP adapters explicitly, including Mypy.
8. Guard or disable `Chatting -> Done` for normal feature tasks.
9. Persist validation results for both accepted and rejected attempts.
10. Keep rejected tasks in the same phase.
11. Write latest checkpoint only after accepted transitions.
12. Add explicit latest-checkpoint resume through `sdlc_resume_task(task_id)`.
13. Persist bounded retry state.
14. Add restart/recovery integration tests.
15. Prove one feature workflow end-to-end.

Do not implement rollback, replay, dashboards, memory, extra workflows, or
multi-agent orchestration before step 15.

## 6. Deferred Systems

### Distributed Execution

Deferred. Single-process runtime is the correct current scope.

### Advanced Memory and Vector Retrieval

Deferred. The MVP does not need semantic memory to validate deterministic
execution.

### Dashboards and Analytics

Deferred. Observability should start as stage-level traces/logs, not a UI.

### Multi-Agent Systems and Team Coordination

Deferred. The core architecture requires centralized orchestration and bounded
autonomy. Parallel teams would obscure runtime correctness.

### Advanced Replay

Deferred. First implement latest-checkpoint resume. Deterministic replay requires
captured prompts, model outputs, tool outputs, filesystem state, and decisions;
the current module does not provide that.

### Rollback

Deferred. Safe rollback requires real workspace file restoration, checkpoint
coordination, validation after restore, and stable phase semantics. The current
rollback module is not operational.

### Enterprise Integrations

Deferred. They do not improve the core execution loop.

## 7. Architecture Risks

| Risk | Severity | Correction |
|---|---|---|
| Documentation overstates readiness | High | Keep statuses operational, not file-based |
| Validation is not authoritative | High | Wire ToolExecutor + ToolGate into submit path |
| Checkpoints exist without recovery | High | Implement latest checkpoint restore/resume |
| Too many scaffolded systems distract from MVP | High | Defer them explicitly |
| Non-feature workflows imply false support | Medium | Reject/defer until graph selection is real |
| LLM judge fail-open hides quality failures | Medium | Make fail policy explicit and test it |

## 8. MVP Readiness Rule

A subsystem can be marked operationally integrated only when:

- the app initializes it when needed,
- the authoritative runtime path calls it,
- its result can change accept/reject behavior,
- its state is persisted if recovery depends on it,
- an integration test covers success and failure behavior.

Anything else is `file exists`, `scaffolded`, or `partially wired`.

---


# FILE: planning/execution/MVP-COMPLETION.md

# MVP Completion Gates

## Purpose

This file defines the evidence required to call Foundry MVP complete. It is not
a roadmap and not an architecture document. It is a release gate for one
operational deterministic feature workflow.

## MVP Scope

MVP includes:

- feature workflow only;
- one authoritative FSM;
- one submit pipeline;
- one ToolExecutor path;
- one ToolGate path;
- SQLite task authority;
- latest checkpoint path;
- bounded retries;
- latest-checkpoint recovery/resume;
- deterministic integration tests.

MVP excludes:

- rollback;
- advanced replay;
- dashboards;
- advanced memory;
- team coordination;
- autonomous controllers;
- distributed execution;
- non-feature workflows;
- enterprise integrations.

## Completion Checklist

| Gate | Evidence Required | Status |
|---|---|---|
| Feature-only workflow enforced | Test showing `feature` accepted and non-feature rejected/unsupported | **Passed** |
| Submit pipeline staged | Tests for phase mismatch, invalid status, invalid target, schema failure | **Passed** |
| Schema validation explicit | Test proving schema failure skips judge and does not advance | **Passed** |
| ToolExecutor wired | Runtime context initializes executor and validation uses it | **Passed** |
| ToolExecutor payload stable | Adapter calls use `task_id`, `phase`, workspace-root `path`, `timeout_s` | **Passed** |
| ToolGate wired | Coding/Testing fail when gate fails and advance when gate passes | **Passed** |
| ToolGate mapping stable | ToolExecutor results map to pass/fail/transient/unsupported/terminal outcomes | **Passed** |
| Mypy policy explicit | Missing/unhealthy Mypy fails or returns unsupported; never silent pass | **Passed** |
| Chatting shortcut governed | `Chatting -> Done` rejected or explicitly early-completed with persisted reason | **Passed** |
| Rejected attempts persisted | Status/history show rejected phase attempts after reload | **Passed** |
| Checkpoint write correct | Accepted transition writes latest checkpoint | **Passed** |
| Resume works | Restart test and `sdlc_resume_task` resume/reconcile latest accepted phase | **Passed** |
| Retry bounded | Transient retry succeeds within ceiling and exhausts deterministically | **Passed** |
| SQLite authority preserved | Task phase/history/status remain consistent across runtime paths | **Passed** |
| Deferred systems absent | MVP path does not depend on rollback, replay, memory, dashboard, teams | **Passed** |

### Evidence Details

**Feature-only workflow enforced** — `app.py:342-347`: `if mode != "feature"` raises
`ValueError` with clear message. Tests: `TestModeEnforcement.test_feature_mode_accepted`,
`test_bugfix_mode_rejected`, `test_refactor_mode_rejected` in `test_integration.py`.

**Submit pipeline staged** — `phase.py:283-547`. Pipeline stages in order: load from
SQLite → reject missing → reject terminal status → reject phase mismatch → guard
Chatting->Done → budget check → FSM resolution → schema validation → judge → ToolGate
→ phase mutation + checkpoint. Tests: `TestTaskLifecycle` (missing/done/cancelled/stalled
rejection, phase mismatch, invalid target, Chatting->Done guard).

**Schema validation explicit** — `phase.py:347` calls `validate_phase_output()` after
FSM resolution (line 343) and before judge evaluation (line 380). Schema failure returns
early at line 363, skipping judge, debate, and gates. Tests: `TestSchemaValidation`
(5 tests including `test_judge_skipped_on_schema_failure`).

**ToolExecutor wired** — `app.py:245-248`: `ToolExecutor(default_timeout_s=30.0, max_retries=1)`
instantiated during lifespan. RuffAdapter, MypyAdapter, PytestAdapter registered. Passed
to `submit_output` via app context. Test: `TestToolGates.test_tool_executor_registration`.

**ToolExecutor payload stable** — `_execute_gates` at `phase.py:214-219` standardizes
payload as `{"task_id": task_id, "phase": phase, "path": workspace_path, "timeout_s": 30}`.
Test: `TestToolGates.test_adapter_payload_shape`.

**ToolGate wired** — `app.py:258-266`: `ToolGate(gate_order=[("lint", "ruff"), ("types", "mypy"), ("tests", "pytest")])`.
Phase exceptions: Coding skips tests, Testing skips lint+types, non-code phases skip all.
`_requires_tool_gate()` at `phase.py:185-186` returns true only for Coding/Testing.
Tests: `TestGateFailureE2E` (2 tests), `TestToolGates` (multiple tests for pass/fail).

**ToolGate mapping stable** — `_map_to_gate_result` at `phase.py:189-203` maps
ToolExecutor results to GateResult with `failure_class` propagation. Missing adapter
returns `failure_class="not_found"` (tool_executor.py:84-91). Timeout returns
`failure_class="timeout"` (tool_executor.py:140-147). Real failures return
`failure_class="permanent"` via `_normalize` (tool_executor.py:210-231).
Test: `TestToolGates.test_result_mapping`.

**Mypy policy explicit** — Missing Mypy adapter returns `failure_class="not_found"`
with explicit error. Types gate fails, never passes silently.
Test: `TestToolGates.test_missing_mypy_returns_failed_result`.

**Chatting shortcut governed** — `phase.py:327-332`: `if phase == "Chatting" and next_phase == "Done"`
returns `accepted: false` with explicit error. Test: `TestTaskLifecycle.test_chatting_to_done_guarded`.

**Rejected attempts persisted** — Schema rejection persisted at `phase.py:349-362`
(PhaseRecord with REJECTED status). Judge rejection at lines 396-413. Gate rejection
at lines 489-506. All persist via write_queue. `get_status` exposes history.
Tests: `TestSchemaValidation.test_invalid_specs_visible_after_status`,
`test_rejected_attempt_survives_reload`.

**Checkpoint write correct** — `phase.py:531-547`: after accepted transition,
`Checkpoint(task_id, phase=resolved, history=..., iteration_count=...)` written
via `checkpoint_mgr.save()`. Tests: `TestFeatureWorkflowE2E` verifies checkpoint
file exists per transition with correct phase and history length.

**Resume works** — `resume_task()` at `task.py:113-199`. Missing task restore from
checkpoint, phase mismatch detection, history length mismatch detection, corrupt
checkpoint handling. MCP handler `sdlc_resume_task` registered in `app.py`.
Tests: `TestResumeTask` (5 tests), `TestRestartResume` (2 tests).

**Retry bounded** — Retry loop at `phase.py:433-512`. Pre-checks `task.retry_count`
against `MAX_GATE_RETRY_CEILING=3`. Transient/timeout failures increment retry_count,
persist, apply exponential backoff, retry. Permanent failures return immediately.
Ceiling exhaustion marks task STALLED. Tests: `TestRecoveryRetryE2E` (3 tests),
`TestBoundedTransientRetry` (2 tests).

**SQLite authority preserved** — All state reads prefer SQLite: `store.get_task()`
at `phase.py:301`, `task.py:56`. Checkpoints are secondary — used only for recovery
(`resume_task` at `task.py:113`). Checkpoint mismatch causes explicit failure, not
silent fallback. No code path mutates state without SQLite persistence via write queue.
Tests: `TestRestartResume.test_restart_resume_checkpoint_sqlite_consistency`.

**Deferred systems absent from MVP path** — No rollback, replay, dashboard, advanced
memory, or team coordination code exists in `sdlc/runtime/`, `sdlc/engine/`, or
`sdlc/models.py`. All explicitly marked "deferred" in planning docs.
`planning/MASTER-ROADMAP.md` confirms these are post-MVP.

## Required Test Evidence

Target tests may live in existing test files or new focused files under
`sdlc/tests/`.

Required scenarios:

| # | Scenario | Test | Status |
|---|---|---|---|
| 1 | Create feature task and complete all phases to Done | `TestFeatureWorkflowE2E.test_feature_workflow_reaches_done` | **Passed** |
| 2 | Submit invalid phase and verify rejection | `TestTaskLifecycle.test_phase_mismatch_rejection` | **Passed** |
| 3 | Submit invalid Review target and verify rejection | `TestTaskLifecycle.test_invalid_target_rejection` | **Passed** |
| 4 | Submit schema-invalid Specs output and verify no advancement | `TestSchemaValidation.test_invalid_specs_rejected` | **Passed** |
| 5 | Submit Coding output with failing validation and verify no advancement | `TestGateFailureE2E.test_coding_gate_failure_preserves_phase_and_no_checkpoint` | **Passed** |
| 6 | Submit Coding output with passing validation and verify advancement | `TestFeatureWorkflowE2E.test_feature_workflow_reaches_done` (Coding step) | **Passed** |
| 7 | Submit Testing output with failing validation and verify no advancement | `TestGateFailureE2E.test_testing_gate_failure_preserves_phase_and_no_checkpoint` | **Passed** |
| 8 | Persist rejected attempt and verify via status/history after reload | `TestSchemaValidation.test_rejected_attempt_survives_reload` | **Passed** |
| 9 | Restart server after accepted checkpoint and verify resume | `TestRestartResume.test_restart_resume_preserves_phase_and_history` | **Passed** |
| 10 | Invoke `sdlc_resume_task(task_id)` and verify latest-checkpoint reconciliation | `TestRestartResume.test_restart_resume_checkpoint_sqlite_consistency` | **Passed** |
| 11 | Simulate transient validation failure and verify bounded retry | `TestRecoveryRetryE2E.test_transient_failure_then_success` | **Passed** |
| 12 | Simulate retry exhaustion and verify non-advancing terminal/stalled outcome | `TestRecoveryRetryE2E.test_transient_exhaustion_stalls` | **Passed** |
| 13 | Simulate missing/unhealthy Mypy and verify explicit unsupported/failed gate | `TestToolGates.test_missing_mypy_returns_failed_result` | **Passed** |
| 14 | Attempt `Chatting -> Done` on normal feature task and verify no silent skip | `TestTaskLifecycle.test_chatting_to_done_guarded` | **Passed** |

## Runtime Invariants at Completion

- `submit_output` is the only phase-transition authority.
- SQLite is task/history/status authority.
- Checkpoint is a recovery snapshot, not normal-state authority.
- ToolExecutor owns validation command execution.
- ToolGate owns validation accept/reject decision for code phases.
- Coding and Testing cannot advance without passing required gates.
- Rejections do not write accepted checkpoints.
- Retry ceilings are hard.
- Non-feature workflows are not silently accepted.
- `Chatting -> Done` is disabled or explicitly governed.
- Missing required adapters cannot silently pass.

## Completion Decision

MVP is complete only when all checklist items are `Passed` with linked test
evidence or command output. Partial implementation is not MVP completion.

## Test Results

```
$ pytest sdlc/tests/ -x
421 passed in 184.82s (0:03:04)
0 failures, 0 errors
```

All 14 required test scenarios covered. All 15 completion gates passed.
All 11 runtime invariants verified.

---


# FILE: planning/execution/PHASE-0.md

# Phase 0: Baseline Enforcement

## Phase Overview

**Goal:** Freeze the corrected MVP boundary in executable terms before runtime code changes begin.

**Rationale:** The project has enough scaffolded modules to create false confidence. Phase 0 prevents implementation drift by making the runtime path, supported workflow, and readiness vocabulary enforceable.

**Dependencies:** Corrected `planning/README.md`, `planning/MASTER-ROADMAP.md`, `planning/RUNTIME-SPEC.md`, `planning/DEPENDENCY-GRAPH.md`.

**Runtime impact:** No behavioral runtime change is required in this phase. It constrains all later implementation.

**Blocking systems:** None.

**Acceptance gates:**

- Planning files agree that MVP is feature-only.
- Planning files agree that `submit_output -> ToolExecutor -> ToolGate -> validation -> checkpoint -> persistence -> recovery` is the authoritative path.
- Deferred systems are not listed as MVP work.
- Non-feature workflows are not treated as operational.

## Task P0-01: Establish Execution Plan Index

**Objective:** Make this execution layer the implementation control surface for MVP work.

**Subsystem:** Planning.

**Priority:** P0.

**Dependencies:** Corrected planning baseline.

**Files/modules involved:**

- `planning/execution/PHASE-0.md`
- `planning/execution/PHASE-1.md`
- `planning/execution/PHASE-2.md`
- `planning/execution/PHASE-3.md`
- `planning/execution/PHASE-4.md`
- `planning/execution/MVP-COMPLETION.md`

**Runtime integration points:** None.

**Expected runtime behavior:** No runtime behavior changes.

**Implementation notes:** Keep execution planning in these phase files. Do not create extra phase specs unless implementation exposes a real gap.

**Failure considerations:** If these files diverge from `MASTER-ROADMAP.md`, the roadmap remains the higher-level source of truth and this layer must be corrected.

### Ordered Subtasks

1. Create `planning/execution/`.
2. Add one file per implementation phase.
3. Define each phase by runtime wiring tasks, not subsystem aspirations.
4. Link every task to concrete files and runtime integration points.
5. Keep all deferred systems out of MVP tasks.

### Runtime Invariants

- No new runtime boundary is introduced.
- The feature workflow remains the only MVP workflow.
- SQLite remains the MVP task authority.

### Validation Requirements

- Review all files for deferred-system leakage.
- Confirm no phase depends on rollback, replay, dashboard, memory, or multi-agent coordination.
- Done when all phase files exist and match corrected MVP scope.

## Task P0-02: Enforce MVP Vocabulary

**Objective:** Ensure implementation status cannot be reported as complete based only on file existence.

**Subsystem:** Planning and status reporting.

**Priority:** P0.

**Dependencies:** P0-01.

**Files/modules involved:**

- `planning/README.md`
- `planning/MASTER-ROADMAP.md`
- `planning/execution/*.md`

**Runtime integration points:** None.

**Expected runtime behavior:** No runtime behavior changes.

**Implementation notes:** Use only these status terms: `file exists`, `scaffolded`, `partially wired`, `operationally integrated`, `production-ready`, `deferred`, `non-operational concept`.

**Failure considerations:** Avoid `[x]` checklists for modules unless the module is operationally integrated.

### Ordered Subtasks

1. Scan planning files for stale readiness claims.
2. Replace module-complete phrasing with operational status.
3. Mark advanced systems deferred or non-operational where appropriate.
4. Keep MVP status tied to integration tests and runtime behavior.

### Runtime Invariants

- Operational readiness means runtime path integration.
- Production readiness is not an MVP status.

### Validation Requirements

- Search for phrases such as "fully implemented", "all implemented", and "production ready".
- Done when stale claims are absent from `planning/` and root execution docs.

## Task P0-03: Lock Feature-Only Scope

**Objective:** Prevent implementation tasks from drifting into workflow families before feature is operational.

**Subsystem:** Workflow planning.

**Priority:** P0.

**Dependencies:** P0-01.

**Files/modules involved:**

- `planning/TOOLING-AND-WORKFLOWS-SPEC.md`
- `sdlc/runtime/app.py`
- `sdlc/runtime/tools/task.py`
- `sdlc/graphs/feature.yaml`

**Runtime integration points:**

- `sdlc_create_task`
- `get_next_action`
- `submit_output`

**Expected runtime behavior:** Phase 1 implementation must either reject non-feature modes or clearly mark them unsupported until graph selection is real.

**Implementation notes:** Do not wire bugfix/refactor/research/docs in MVP. The existing graph files may remain, but they are not supported workflows.

**Failure considerations:** Accepting a mode while always loading the feature graph is a false capability and must be corrected in Phase 1.

### Ordered Subtasks

1. Keep `feature` as the only executable workflow in execution plans.
2. Include unsupported-mode correction in Phase 1.
3. Exclude workflow-specific budgets and model routing from MVP.

### Runtime Invariants

- One workflow.
- One FSM.
- One submit pipeline.

### Validation Requirements

- Done when Phase 1 includes a concrete non-feature mode handling task.
- Done when no Phase 0-4 task requires non-feature graphs.


---


# FILE: planning/execution/PHASE-1.md

# Phase 1: Single Submit Pipeline

## Phase Overview

**Goal:** Make `sdlc_submit_output` the only phase-transition authority and turn the current implicit flow into explicit, testable runtime stages.

**Rationale:** ToolGate, retry, and recovery cannot be safely integrated while the submit path is a loose sequence of inline operations. This phase creates the stable spine that later phases wire into.

**Dependencies:** Phase 0 complete.

**Runtime impact:** `submit_output` gains explicit stage ordering, clearer rejection behavior, persistent rejected attempts, and feature-only workflow truth.

**Blocking systems:**

- Current submit flow advances without an explicit deterministic validation stage.
- Rejected attempts persist only partially.
- Non-feature modes are accepted even though runtime always loads the feature graph.

**Acceptance gates:**

- Invalid task status cannot advance.
- Invalid phase cannot advance.
- Invalid transition target cannot advance.
- `Chatting -> Done` cannot be used as an accidental shortcut for normal feature tasks.
- Deterministic schema failures cannot advance.
- Rejected attempts are visible in task history/status.
- Non-feature modes are rejected or explicitly unsupported.

## Task P1-01: Stage the Submit Pipeline

**Objective:** Refactor `submit_output` into explicit ordered stages without changing architecture.

**Subsystem:** Orchestration Runtime.

**Priority:** P0.

**Dependencies:** P0-01, P0-02.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/app.py`
- `sdlc/models.py`
- `sdlc/engine/orchestrator.py`
- `sdlc/engine/execution_policy.py`
- `sdlc/engine/schema_checks.py`
- `sdlc/engine/judge.py`
- `sdlc/runtime/write_queue.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- MCP tool `sdlc_submit_output`
- `phase_tools.submit_output(...)`
- `OrchestratorFSM.submit(...)`
- `ExecutionPolicy.check_budget(...)`
- `WriteQueue.enqueue(...)`

**Expected runtime behavior:**

- Submit loads the task first.
- Submit rejects missing, cancelled, done, or stalled tasks.
- Submit rejects phase mismatch before any validation or mutation.
- Submit resolves the target transition before accepting output.
- Submit rejects `Chatting -> Done` for normal feature tasks unless an explicit
  early-completion policy marks and persists the reason.
- Submit does not mutate current phase until all acceptance gates pass.

**Implementation notes:**

- Introduce private helper functions in `sdlc/runtime/tools/phase.py` only if they reduce stage ambiguity.
- Do not create a new orchestrator subsystem.
- Keep existing `OrchestratorFSM` as the transition authority.
- Keep existing `ExecutionPolicy` as the minimal budget gate.

**Failure considerations:**

- A helper raising unexpectedly must return a structured rejected result, not leave partial writes.
- Any write before final acceptance must be explicitly for rejected-attempt persistence.

### Ordered Subtasks

1. Identify current stage boundaries in `submit_output`.
2. Add explicit task-status guard for `DONE`, `CANCELLED`, and `STALLED`.
3. Keep phase mismatch check before budget and FSM work.
4. Resolve candidate next phase through `OrchestratorFSM.submit`.
5. Add explicit guard for `Chatting -> Done` normal feature submissions.
6. Move task mutation until after validation success.
7. Ensure every rejection path returns `accepted: false`.
8. Add integration tests for missing task, phase mismatch, invalid target, guarded `Chatting -> Done`, and done/cancelled/stalled task.

### Runtime Invariants

- Deterministic phase transition remains owned by `OrchestratorFSM`.
- SQLite remains task authority.
- No accepted transition happens before all gates pass.
- Rejection does not advance phase.
- Normal feature tasks cannot skip directly from `Chatting` to `Done`.

### Validation Requirements

- Unit tests for helper functions if introduced.
- Integration tests through MCP or direct phase tool invocation.
- Failure-path validation for invalid phase and invalid target.
- Done when current happy-path behavior still works and new rejection paths are covered.

## Task P1-02: Make Schema Validation Explicit

**Objective:** Run deterministic schema validation as its own stage before LLM judge.

**Subsystem:** Validation.

**Priority:** P0.

**Dependencies:** P1-01.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/engine/schema_checks.py`
- `sdlc/engine/judge.py`
- `sdlc/models.py`
- `sdlc/tests/test_phase1.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- `submit_output` deterministic validation stage.
- Existing `validate_phase_output(...)`.
- Existing `JudgeEngine.evaluate(...)`.

**Expected runtime behavior:**

- Schema validation runs before judge.
- Schema failure is a deterministic rejection.
- Judge does not run when schema fails.
- Schema rejection is persisted as a rejected attempt.

**Implementation notes:**

- Avoid duplicating validation rules.
- If `JudgeEngine.evaluate` still calls schema checks internally, that is acceptable temporarily, but `submit_output` must own the first deterministic rejection.
- Keep Chatting rules minimal and deterministic.

**Failure considerations:**

- Schema validation failures are not retryable transient failures.
- Schema failure must not trigger debate or tool gates.

### Ordered Subtasks

1. Import/use `validate_phase_output` in `phase.py`.
2. Run schema checks after FSM target resolution and before judge.
3. Build a structured failure payload from violations.
4. Persist rejected attempt with reason `schema_validation_failed`.
5. Add tests proving judge is skipped on schema failure.

### Runtime Invariants

- Deterministic validation precedes probabilistic validation.
- Schema rejection keeps current phase unchanged.
- Schema failures are stable for same input.

### Validation Requirements

- Unit tests for schema violation payload shape.
- Integration tests for invalid Specs, Planning, Review, and Testing output.
- Done when schema failure never advances the task.

## Task P1-03: Persist Rejected Attempts Consistently

**Objective:** Make rejected submissions recoverable and inspectable.

**Subsystem:** Persistence.

**Priority:** P0.

**Dependencies:** P1-01, P1-02.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/tools/task.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/runtime/write_queue.py`
- `sdlc/models.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- `WriteOp(target="task", action="update", ...)`
- `WriteOp(target="phase_output", action="create", ...)`
- `sdlc_get_status`

**Expected runtime behavior:**

- Rejected attempts append a `PhaseRecord` with status `REJECTED`.
- Rejected attempts are saved to phase history.
- Task remains in same `current_phase`.
- Status/history expose the latest rejected attempt.

**Implementation notes:**

- Use existing `PhaseRecord` rather than adding new models unless absolutely required.
- Include error/reason, iteration count, and validation metadata where available.
- Avoid checkpointing rejected attempts unless later recovery semantics explicitly require it.

**Failure considerations:**

- If rejected-attempt persistence fails, return the write failure rather than pretending rejection was recorded.
- Do not partially advance task on failed write.

### Ordered Subtasks

1. Create one helper to append rejected phase record.
2. Persist task update after appending rejected record.
3. Persist phase output with status `rejected`.
4. Update `get_status` only if current history output is insufficient.
5. Add tests for rejected attempt visibility.

### Runtime Invariants

- Rejection does not advance.
- SQLite task state and phase history do not contradict each other.
- Iteration count changes are deterministic and persisted.

### Validation Requirements

- Integration test: submit invalid Specs, call status, verify phase unchanged and rejection visible.
- Integration test: restart or reload store and verify rejection remains.
- Done when rejected attempts are not invisible runtime events.

## Task P1-04: Enforce Feature-Only Mode Truth

**Objective:** Remove false support for non-feature workflows during MVP.

**Subsystem:** Workflow Runtime.

**Priority:** P0.

**Dependencies:** P0-03.

**Exact files/modules involved:**

- `sdlc/runtime/app.py`
- `sdlc/runtime/tools/task.py`
- `sdlc/tests/test_integration.py`
- `sdlc/tests/test_templates.py`

**Exact runtime integration points:**

- MCP tool `sdlc_create_task`
- Task `mode` field.

**Expected runtime behavior:**

- `mode="feature"` succeeds.
- Non-feature modes return explicit unsupported-mode error until mode-to-graph selection is implemented.
- Runtime does not imply bugfix/refactor/research/docs support.

**Implementation notes:**

- Do not delete existing graph files.
- Do not wire additional graph selection in MVP unless it becomes necessary for feature correctness.
- Error text should say non-feature workflows are deferred.

**Failure considerations:**

- Avoid raising unhandled exceptions that break MCP response shape.
- Existing tests expecting accepted non-feature modes must be corrected to the new MVP boundary.

### Ordered Subtasks

1. Change supported modes in `sdlc_create_task` to `{"feature"}`.
2. Return or raise a clear unsupported-mode error for other modes.
3. Add integration test for `feature` accepted.
4. Add integration test for `bugfix` rejected.
5. Leave graph template tests as template existence tests, not workflow support tests.

### Runtime Invariants

- One workflow.
- One authoritative FSM.
- No false capability.

### Validation Requirements

- MCP integration tests for supported and unsupported modes.
- Done when non-feature mode cannot silently run the feature graph.

---


# FILE: planning/execution/PHASE-2.md

# Phase 2: ToolExecutor and ToolGate Enforcement

## Phase Overview

**Goal:** Make Coding and Testing transitions depend on governed validation through ToolExecutor and ToolGate.

**Rationale:** The runtime cannot claim autonomous engineering correctness while code phases advance without lint/type/test validation. This phase turns validation from scaffolded modules into authoritative runtime behavior.

**Dependencies:** Phase 1 complete.

**Runtime impact:** Coding/Testing submissions run validation before phase advancement. Failed validation persists rejection and keeps the phase unchanged.

**Blocking systems:**

- ToolExecutor exists but is not initialized by app lifespan.
- ToolGate exists but is not called by submit flow.
- MVP adapters are not registered into a validation path.

**Acceptance gates:**

- ToolExecutor is initialized in runtime context.
- ToolGate is initialized in runtime context.
- Coding/Testing failing validation blocks transition.
- Coding/Testing passing validation allows transition.
- Gate result is persisted.
- Required adapter absence is explicit failure/unsupported, not a silent pass.

## Task P2-01: Initialize MVP ToolExecutor

**Objective:** Construct ToolExecutor during app lifespan and make it available to phase tools.

**Subsystem:** Execution Runtime.

**Priority:** P0.

**Dependencies:** P1-01.

**Exact files/modules involved:**

- `sdlc/runtime/app.py`
- `sdlc/runtime/tool_executor.py`
- `sdlc/adapters/base.py`
- `sdlc/adapters/tools/ruff.py`
- `sdlc/adapters/tools/mypy.py`
- `sdlc/adapters/tools/pytest.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- `lifespan(...)`
- `SDLCAppContext`
- `sdlc_submit_output(...)`
- `phase_tools.submit_output(...)`

**Expected runtime behavior:**

- App lifespan creates one ToolExecutor instance.
- MVP adapters are registered with the executor.
- Phase tools receive the executor via context injection.
- Missing optional adapter policy is explicit.
- MVP adapter payload is stable: `task_id`, `phase`, workspace-root `path`, `timeout_s`.

**Implementation notes:**

- Register only MVP adapters: Ruff, Mypy, Pytest.
- If adapter healthchecks are too strict for local dev, expose health status but do not silently mark required validation passed.
- Do not introduce a new tool gateway module.

**Failure considerations:**

- If a required adapter is unavailable, Coding/Testing validation must fail closed or return explicit unsupported.
- Mypy cannot silently pass the `types` gate when missing or unhealthy.
- Startup should not crash for optional adapter absence unless configured as required.

### Ordered Subtasks

1. Add `tool_executor` field to `SDLCAppContext`.
2. Instantiate `ToolExecutor` in `lifespan`.
3. Instantiate Ruff, Mypy, and Pytest adapters.
4. Register adapters with ToolExecutor.
5. Pass ToolExecutor into `phase_tools.submit_output`.
6. Standardize the adapter payload:
   `{"task_id": task_id, "phase": phase, "path": workspace_path, "timeout_s": 30}`.
7. Add tests that context contains executor and required adapters are known.
8. Add test for missing/unhealthy Mypy returning explicit unsupported/failed result.

### Runtime Invariants

- Tool execution is governed by ToolExecutor.
- Phase code does not call validation adapters directly.
- ToolExecutor does not decide phase transitions.
- ToolExecutor payload shape is deterministic across adapters.

### Validation Requirements

- Unit test ToolExecutor registration if not already covered.
- Integration test server startup with executor initialized.
- Done when submit flow can receive executor without changing behavior yet.

## Task P2-02: Initialize MVP ToolGate

**Objective:** Construct ToolGate with deterministic MVP gate order and pass it into submit flow.

**Subsystem:** Validation Runtime.

**Priority:** P0.

**Dependencies:** P2-01.

**Exact files/modules involved:**

- `sdlc/runtime/app.py`
- `sdlc/runtime/tool_gate.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/tests/test_phase*.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- `lifespan(...)`
- `SDLCAppContext`
- `phase_tools.submit_output(...)`

**Expected runtime behavior:**

- App lifespan creates one ToolGate instance.
- Gate order is `lint -> types -> tests` for Coding/Testing.
- Other phases have no tool gate for MVP.
- Missing/unhealthy required gate is a gate failure or unsupported result.

**Implementation notes:**

- Use existing ToolGate sequence mechanisms.
- If ToolGate names differ from adapter capability names, add minimal mapping in phase tool code, not a new subsystem.
- Required result mapping is local and deterministic:
  pass, fail, transient execution failure, unsupported, terminal adapter failure.

**Failure considerations:**

- Gate order must not depend on dictionary iteration.
- Gate exceptions must not silently disable Coding/Testing validation.

### Ordered Subtasks

1. Add `tool_gate` field to `SDLCAppContext`.
2. Instantiate ToolGate with MVP order.
3. Define helper for phases requiring tool validation.
4. Pass ToolGate into `phase_tools.submit_output`.
5. Add mapper from ToolExecutor result to ToolGate result.
6. Add unit test for phase-to-gate behavior and result mapping.

### Runtime Invariants

- Gate order is deterministic.
- ToolGate evaluates results; it does not execute tools.
- Coding/Testing are the only MVP gated phases.
- Missing Mypy cannot become a passing `types` gate.

### Validation Requirements

- Unit test ToolGate order.
- Integration test non-code phases do not require ToolGate.
- Done when ToolGate is available to submit flow.

## Task P2-03: Execute Validation Before Coding/Testing Advancement

**Objective:** Wire ToolExecutor and ToolGate into `submit_output` before phase mutation.

**Subsystem:** Authoritative Validation.

**Priority:** P0.

**Dependencies:** P2-01, P2-02, P1-03.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/tool_executor.py`
- `sdlc/runtime/tool_gate.py`
- `sdlc/adapters/tools/ruff.py`
- `sdlc/adapters/tools/mypy.py`
- `sdlc/adapters/tools/pytest.py`
- `sdlc/models.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- `phase_tools.submit_output(...)`
- ToolExecutor `execute(...)` or `execute_gate(...)`
- ToolGate `evaluate_sequence(...)`
- WriteQueue task/phase_output persistence.

**Expected runtime behavior:**

- Coding and Testing submissions run lint, types, tests before transition.
- First required failing gate blocks transition.
- Passing gate sequence allows normal FSM transition.
- Gate summary is returned in submit result.
- Gate summary is persisted.

**Implementation notes:**

- Execute validation after schema/judge and before task.current_phase mutation.
- Use normalized ToolExecutor result to build ToolGate `GateResult`.
- Keep working directory and file selection conservative; use repository root/current task context already available.
- Do not add coverage/security/benchmark gates.
- For MVP, `path` means workspace root. Changed-file targeting is post-MVP.

**Failure considerations:**

- Tool timeout is a ToolExecutor failure and may be retryable only if classified transient.
- Real test/lint/type failure is not a transient runtime failure.
- Missing required tool is a validation failure unless explicitly configured otherwise.
- Missing required Mypy is explicit unsupported/failed, not a silent skip.

### Ordered Subtasks

1. Add parameters `tool_executor` and `tool_gate` to `phase_tools.submit_output`.
2. Add helper `_requires_tool_gate(phase)`.
3. Add helper to execute MVP gate sequence through ToolExecutor.
4. Convert ToolExecutor results into ToolGate results.
5. On failed ToolGate result, persist rejected attempt with gate summary.
6. On passed ToolGate result, include gate summary in accepted phase output.
7. Add tests for ToolExecutor payload shape.
8. Add tests for failing lint/type/test blocking transition.
9. Add tests for passing validation allowing transition.

### Runtime Invariants

- No code phase advances without validation.
- Tool validation cannot mutate task phase directly.
- Gate failure keeps current phase unchanged.
- Accepted transition writes checkpoint only after gate pass.
- Gate result mapping is deterministic and auditable.

### Validation Requirements

- Unit tests for validation helper behavior.
- Integration test using fake or controlled adapters for pass/fail.
- Runtime check that Coding cannot reach Review when gate fails.
- Done when failing validation blocks and passing validation advances.

## Task P2-04: Persist Validation Results

**Objective:** Make validation outcomes recoverable and inspectable.

**Subsystem:** Persistence.

**Priority:** P0.

**Dependencies:** P2-03.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/runtime/tools/task.py`
- `sdlc/models.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- Phase history rows.
- Task history.
- `sdlc_get_status`.

**Expected runtime behavior:**

- Accepted Coding/Testing records include validation summary.
- Rejected Coding/Testing records include failed gate, errors, and summary.
- Status/history can explain latest validation failure.

**Implementation notes:**

- Prefer storing validation metadata in existing phase output payloads.
- Avoid schema migrations unless current JSON blob fields cannot represent required data.

**Failure considerations:**

- Validation result persistence failure should fail the submit response rather than lose audit data.

### Ordered Subtasks

1. Define validation summary shape in phase output payload.
2. Include validation summary on accepted phase output.
3. Include validation summary on rejected phase output.
4. Ensure `get_status` surfaces persisted history.
5. Add persistence tests.

### Runtime Invariants

- Persisted state explains accept/reject decision.
- SQLite remains source of truth.
- Checkpoint reflects accepted state only.

### Validation Requirements

- Integration test: validation failure visible after store reload.
- Integration test: validation pass summary visible after accepted transition.
- Done when validation outcomes survive process lifetime.

---


# FILE: planning/execution/PHASE-3.md

# Phase 3: Checkpoint Restore and Bounded Recovery

## Phase Overview

**Goal:** Make accepted progress recoverable and transient failures bounded.

**Rationale:** Checkpoint files currently exist as snapshots, but recovery is not operational. This phase turns latest checkpoint restore/resume and minimal retry handling into real runtime behavior without introducing advanced replay or rollback.

**Dependencies:** Phase 1 and Phase 2 complete.

**Runtime impact:** Runtime can resume from persisted accepted state and avoids infinite retry loops.

**Blocking systems:**

- Latest checkpoint restore is not wired.
- Retry counts are not persisted.
- Exhausted failures do not consistently stall or return terminal non-advancing results.

**Acceptance gates:**

- Accepted transitions survive restart.
- Latest checkpoint can restore missing task state when explicitly invoked.
- `sdlc_resume_task(task_id)` is the explicit MVP recovery entrypoint.
- Retry ceilings are persisted and enforced.
- Exhausted transient failures cannot loop forever.

## Task P3-01: Define Latest Checkpoint Resume Path

**Objective:** Add operational restore/resume behavior using existing SQLite store and base CheckpointManager.

**Subsystem:** Recovery.

**Priority:** P0.

**Dependencies:** P1-03, P2-04.

**Exact files/modules involved:**

- `sdlc/runtime/app.py`
- `sdlc/runtime/tools/task.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/engine/checkpoint.py`
- `sdlc/models.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- App lifespan initialization.
- Existing `CheckpointManager.restore(...)`.
- Existing `SqliteStore.restore_checkpoint(...)`.
- Task status/get next action after restart.
- MCP tool `sdlc_resume_task(task_id)`.

**Expected runtime behavior:**

- Normal task reads prefer SQLite.
- `sdlc_resume_task(task_id)` can restore from latest checkpoint when task state is missing or explicitly requested.
- SQLite/checkpoint disagreement is reported, not silently hidden.

**Implementation notes:**

- Do not introduce versioned checkpoints for MVP.
- Do not wire `EnhancedCheckpointManager` unless latest restore cannot be done with current checkpoint manager.
- Add minimal `sdlc_resume_task(task_id)` if absent. This is an MVP entrypoint,
  not a new subsystem.
- Normal status reads must not silently mutate state.

**Failure considerations:**

- Corrupt checkpoint returns explicit recovery failure.
- Missing checkpoint returns explicit not-recoverable result.
- Divergent SQLite/checkpoint state must not be silently overwritten.

### Ordered Subtasks

1. Document current checkpoint write shape in code comments or tests.
2. Add helper to load latest checkpoint for task.
3. Add helper to compare checkpoint phase/history with SQLite task state.
4. Add MCP/runtime handler `sdlc_resume_task(task_id)`.
5. Add recovery path for missing task with existing checkpoint.
6. Add explicit mismatch result for divergent states.
7. Add integration tests for restore success, missing checkpoint, and mismatch.

### Runtime Invariants

- SQLite is normal task authority.
- Checkpoint is recovery snapshot.
- Accepted phase history is not silently discarded.
- Resume is explicit and does not silently overwrite mismatches.

### Validation Requirements

- Unit tests for checkpoint/task comparison helper.
- Integration test: create task, advance, restart, get same phase/history.
- Integration test: invoke `sdlc_resume_task` to restore/reconcile latest checkpoint.
- Integration test: remove/corrupt task state if feasible, restore from checkpoint.
- Done when checkpoint restore is operational and bounded.

## Task P3-02: Persist Minimal Retry State

**Objective:** Store retry count and last failure reason needed for deterministic bounded retry.

**Subsystem:** Recovery and Persistence.

**Priority:** P0.

**Dependencies:** P1-03, P2-04.

**Exact files/modules involved:**

- `sdlc/models.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/runtime/write_queue.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- Task model persisted in SQLite.
- Rejected phase record.
- Validation failure paths in submit flow.

**Expected runtime behavior:**

- Retry count persists across process restart.
- Last failure reason persists.
- Retry count is scoped to task and current phase.

**Implementation notes:**

- Prefer adding minimal fields to `Task` only if current `iteration_count` is not sufficient.
- Do not implement five-level escalation.
- Do not create a separate retry database.

**Failure considerations:**

- Retry state must reset or advance deterministically after accepted phase transition.
- Retry counters must not count deterministic schema failures as transient retries.

### Ordered Subtasks

1. Decide whether existing `iteration_count` can represent MVP retry ceilings.
2. If not, add minimal persisted retry metadata to `Task`.
3. Update rejected transient failure path to increment retry count.
4. Update accepted transition path to clear phase-scoped retry failure state.
5. Add persistence tests across store reload.

### Runtime Invariants

- Retry state is persisted.
- Retry state does not advance phase.
- Retry ceilings are deterministic.

### Validation Requirements

- Unit test task model serialization/deserialization for retry metadata if added.
- Integration test retry count survives restart.
- Done when retry decisions do not depend only on memory.

## Task P3-03: Implement Bounded Transient Retry

**Objective:** Retry only transient runtime failures within a hard ceiling.

**Subsystem:** Recovery.

**Priority:** P0.

**Dependencies:** P3-02, P2-03.

**Exact files/modules involved:**

- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/tool_executor.py`
- `sdlc/engine/execution_policy.py`
- `sdlc/models.py`
- `sdlc/tests/test_integration.py`

**Exact runtime integration points:**

- ToolExecutor failure classification.
- Judge/model failure handling.
- Submit rejected/stalled result.

**Expected runtime behavior:**

- Transient ToolExecutor failures retry up to ceiling.
- Transient judge/model failures follow explicit policy.
- Deterministic schema failures do not retry.
- Real lint/type/test failures do not retry as runtime failures.
- Missing required adapter, checkpoint corruption, and SQLite/checkpoint mismatch do not retry as transient.
- Exhaustion returns non-advancing terminal/stalled result.

**Implementation notes:**

- Keep retry ceiling simple and configurable through existing budget/policy fields if possible.
- Do not implement replanning or rollback in MVP.
- Do not add autonomous loops outside submit.

**Failure considerations:**

- Retrying a failing user test forever is forbidden.
- Retrying missing tool may be terminal dependency failure, not transient retry.

### Ordered Subtasks

1. Classify failures into transient, gate failure, unsupported dependency, and terminal contract/recovery failure.
2. Add retry loop around transient validation execution only.
3. Persist retry count before each retry or after failure.
4. Return final failure without phase advancement on exhaustion.
5. Mark task stalled when configured ceiling is exhausted.
6. Add tests for transient retry success and exhausted retry.

### Runtime Invariants

- No infinite retry.
- Retry does not bypass validation.
- Retry state survives restart.

### Validation Requirements

- Unit tests for classification mapping.
- Integration test with fake transient ToolExecutor failure.
- Integration test with permanent gate failure.
- Integration test proving missing Mypy/checkpoint mismatch is not transient.
- Done when transient and deterministic failures behave differently.

## Task P3-04: Restart/Resume Integration Test

**Objective:** Prove accepted progress survives process restart.

**Subsystem:** Quality and Validation.

**Priority:** P0.

**Dependencies:** P3-01, P3-02.

**Exact files/modules involved:**

- `sdlc/tests/test_integration.py`
- `sdlc/runtime/app.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/engine/checkpoint.py`

**Exact runtime integration points:**

- MCP subprocess startup/shutdown.
- SQLite database path.
- Checkpoint directory.
- `sdlc_get_status`.
- `sdlc_get_next_action`.

**Expected runtime behavior:**

- Create task and advance to a known phase.
- Stop server.
- Restart server using same runtime paths.
- Status reports same task phase/history.
- Next action resumes from latest accepted phase.

**Implementation notes:**

- Keep test bounded and deterministic.
- Use fake/mock judge behavior where needed to avoid live model dependency.
- Avoid tests that hang on external LLM availability.

**Failure considerations:**

- If test requires live Ollama/OpenAI, it is not an MVP CI gate.
- Runtime paths must be isolated per test to avoid leaked state.

### Ordered Subtasks

1. Add fixture that starts server with stable temp runtime directory.
2. Create task and advance at least through Specs or Planning.
3. Stop server cleanly.
4. Restart server with same temp runtime directory.
5. Query status and next action.
6. Assert phase/history consistency.

### Runtime Invariants

- Accepted state survives process lifetime.
- SQLite and checkpoint do not contradict successful resume.
- No external LLM dependency in deterministic recovery test.

### Validation Requirements

- Integration test passes locally and in CI.
- Done when restart/resume behavior is proven.

---


# FILE: planning/execution/PHASE-4.md

# Phase 4: MVP End-to-End Feature Workflow

## Phase Overview

**Goal:** Prove one operational deterministic autonomous execution loop for the feature workflow.

**Rationale:** Earlier phases wire the spine. Phase 4 proves the whole runtime path works under happy path, validation failure, transient failure, and restart.

**Dependencies:** Phases 1, 2, and 3 complete.

**Runtime impact:** Foundry reaches MVP only if this phase passes.

**Blocking systems:**

- Missing end-to-end feature workflow test.
- Potential dependence on live model/tool availability.
- Incomplete status/diagnostic reporting for rejected attempts.

**Acceptance gates:**

- Feature workflow reaches Done.
- ToolGate blocks bad code phases.
- Recovery resumes accepted state.
- Retry exhaustion cannot loop.
- SQLite task authority remains consistent.

## Task P4-01: Build Deterministic Feature Workflow E2E Test

**Objective:** Validate complete feature workflow through the authoritative submit path.

**Subsystem:** Quality and Validation.

**Priority:** P0.

**Dependencies:** P1-01 through P3-04.

**Exact files/modules involved:**

- `sdlc/tests/test_integration.py`
- `sdlc/runtime/app.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/tool_executor.py`
- `sdlc/runtime/tool_gate.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/engine/checkpoint.py`

**Exact runtime integration points:**

- `sdlc_create_task`
- `sdlc_get_next_action`
- `sdlc_submit_output`
- `sdlc_get_status`

**Expected runtime behavior:**

- Feature task advances Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done.
- Each advancement goes through `submit_output`.
- Coding/Testing gate summaries are present.
- Final task status is `done`.

**Implementation notes:**

- Use controlled outputs that satisfy schema.
- Use controlled/fake validation where needed to avoid environment-specific failures.
- Do not require real autonomous code generation for MVP validation; validate runtime execution loop.

**Failure considerations:**

- If live LLM is required, the test is not deterministic.
- If validation depends on installed tools, provide controlled adapters or mark environment requirement explicitly.

### Ordered Subtasks

1. Create deterministic task.
2. Submit valid Chatting output.
3. Submit valid Specs output.
4. Submit valid Planning output.
5. Submit Coding output with passing validation setup.
6. Submit Review output targeting Testing.
7. Submit Testing output with passing validation setup.
8. Assert Done status and persisted history.

### Runtime Invariants

- Every phase transition goes through FSM.
- Tool validation is required only for Coding/Testing.
- Checkpoint follows accepted transitions.

### Validation Requirements

- E2E integration test.
- Status check after completion.
- History length and phase order assertions.
- Done when deterministic feature happy path passes.

## Task P4-02: Validate ToolGate Failure Path End-to-End

**Objective:** Prove bad Coding/Testing submissions cannot advance.

**Subsystem:** Validation.

**Priority:** P0.

**Dependencies:** P2-03, P2-04.

**Exact files/modules involved:**

- `sdlc/tests/test_integration.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/tool_gate.py`
- `sdlc/runtime/tool_executor.py`
- `sdlc/runtime/tools/task.py`

**Exact runtime integration points:**

- Coding `submit_output`.
- Testing `submit_output`.
- `sdlc_get_status`.

**Expected runtime behavior:**

- Failing Coding gate returns `accepted: false`.
- Task remains in Coding.
- Rejected attempt is visible.
- Failing Testing gate returns `accepted: false`.
- Task remains in Testing.

**Implementation notes:**

- Use controlled failing adapter behavior.
- Assert failed gate name and errors are returned.

**Failure considerations:**

- Do not classify real validation failure as transient retry.
- Do not write checkpoint for rejected gate failure.

### Ordered Subtasks

1. Advance task to Coding.
2. Configure validation to fail lint or tests.
3. Submit Coding output.
4. Assert phase remains Coding.
5. Assert rejected attempt persisted.
6. Repeat for Testing.

### Runtime Invariants

- Tool failure blocks phase advancement.
- Rejected gate failure does not checkpoint accepted state.
- SQLite history explains failure.

### Validation Requirements

- Integration tests for Coding and Testing failure.
- Runtime check for unchanged phase.
- Done when bad code cannot advance.

## Task P4-03: Validate Recovery and Retry End-to-End

**Objective:** Prove transient failures and restart recovery are bounded and deterministic.

**Subsystem:** Recovery.

**Priority:** P0.

**Dependencies:** P3-01, P3-02, P3-03, P3-04.

**Exact files/modules involved:**

- `sdlc/tests/test_integration.py`
- `sdlc/runtime/tools/phase.py`
- `sdlc/runtime/store_sqlite.py`
- `sdlc/engine/checkpoint.py`
- `sdlc/runtime/tool_executor.py`

**Exact runtime integration points:**

- ToolExecutor transient failure path.
- Retry persistence.
- Checkpoint restore/resume.
- `sdlc_get_status`.

**Expected runtime behavior:**

- Transient failure retries within ceiling.
- Retry success can proceed only after validation passes.
- Retry exhaustion returns non-advancing terminal/stalled state.
- Restart resumes latest accepted phase.

**Implementation notes:**

- Use fake transient executor behavior in tests if possible.
- Keep retry ceiling low in tests.
- Do not test replay or rollback.

**Failure considerations:**

- Avoid nondeterministic sleep-heavy tests.
- Avoid external network/model dependencies.

### Ordered Subtasks

1. Add transient failure fixture or fake adapter.
2. Test transient failure followed by success.
3. Test transient failure exhaustion.
4. Assert persisted retry count.
5. Restart server and assert phase/status consistency.

### Runtime Invariants

- Retry ceiling is hard.
- Retry does not bypass ToolGate.
- Restart does not erase retry state.

### Validation Requirements

- Integration test for retry success.
- Integration test for retry exhaustion.
- Integration test for restart after accepted checkpoint.
- Done when recovery path is tested with both success and failure.

## Task P4-04: Final MVP Runtime Audit

**Objective:** Verify implementation did not drift beyond corrected MVP boundaries.

**Subsystem:** Release Readiness.

**Priority:** P0.

**Dependencies:** P4-01, P4-02, P4-03.

**Exact files/modules involved:**

- `planning/MASTER-ROADMAP.md`
- `planning/RUNTIME-SPEC.md`
- `planning/DEPENDENCY-GRAPH.md`
- `planning/execution/MVP-COMPLETION.md`
- Runtime files touched in Phases 1-4.

**Exact runtime integration points:** All MVP runtime path points.

**Expected runtime behavior:** MVP behavior is demonstrably limited to the feature workflow and authoritative validation/recovery loop.

**Implementation notes:** This is an audit gate, not a refactor phase.

**Failure considerations:** If any deferred system became necessary, update the plan only if it is directly required for the MVP runtime path.

### Ordered Subtasks

1. Confirm feature-only workflow behavior.
2. Confirm no rollback/replay/dashboard/memory dependency in MVP path.
3. Confirm docs match implemented behavior.
4. Confirm tests cover happy path, validation failure, retry, and restart.
5. Update `MVP-COMPLETION.md` with pass/fail evidence.

### Runtime Invariants

- No architecture expansion.
- No speculative subsystem dependency.
- Operational status matches tests.

### Validation Requirements

- Full targeted test suite passes.
- `git diff --check` passes for changed files.
- Done when MVP completion gates are all satisfied.


---


# FILE: planning/MASTER-ROADMAP.md

# Master Roadmap

> Authoritative runtime integration roadmap. This document tracks operational
> readiness, not module existence.

## Project Status Summary

| Metric | Corrected Status |
|---|---|
| Current implementation state | MCP lifecycle scaffold with deterministic phase progression |
| MVP completeness | Low: core happy path exists, validation/recovery loop is not operational |
| Production readiness | Not ready |
| Current phase | Phase 1: single authoritative submit pipeline |
| Primary blocker | Runtime wiring from `submit_output` through ToolExecutor, ToolGate, checkpoint, persistence, and recovery |
| Implementation rule | Do not mark a subsystem implemented unless it is operationally integrated |

## Operational Status

| Subsystem | Status | Evidence | MVP Role |
|---|---|---|---|
| Feature phase graph | operationally integrated | `PhaseGraph` loaded in app lifespan; feature transitions used by submit flow | Required |
| Task CRUD | operationally integrated | MCP task tools use SQLite via write queue | Required |
| SQLite task store | operationally integrated | Runtime task authority for create/get/update/list/history/checkpoints | Required |
| Write queue | operationally integrated | Used for task, phase output, checkpoint writes | Required |
| Basic latest checkpoint | partially wired | Checkpoint created on accepted submit; restore/resume not wired | Required |
| FSM submit transition | operationally integrated | `submit_output` validates phase and advances with `OrchestratorFSM` | Required |
| Schema checks | partially wired | Run through `JudgeEngine`; not separated as explicit deterministic stage in submit contract | Required |
| Judge engine | partially wired | Called from submit flow; fail-open and no bounded retry/fallback semantics | Required but bounded |
| Debate runtime | partially wired | Runs only on judge rejection; optional and not MVP-critical | Deferred for MVP unless it blocks nothing |
| ToolExecutor | scaffolded | Module exists; not initialized or called by submit flow | Required |
| ToolGate | scaffolded | Sequence evaluator exists; not wired to adapters/executor/submit flow | Required |
| Tool adapters | scaffolded | Individual adapters exist; not registered into runtime gate path | Required subset only |
| Budget handling | partially wired | `ExecutionPolicy.check_budget` checks iterations/runtime; `BudgetController` not on submit path | Required minimal |
| Recovery engine | scaffolded | Module exists; no checkpoint restore/resume integration | Required minimal |
| Retry policy | scaffolded | Module exists; submit flow does not perform bounded retry handling | Required minimal |
| Execution runtime | scaffolded | Module exists; app does not create execution contexts or lock runtime IDs | Required only if used to support deterministic submit path |
| Enhanced checkpoints | scaffolded | Versioned manager exists; app uses base `CheckpointManager` | Defer version chains |
| StateManager | scaffolded | Atomic state files exist; not runtime authority | Defer or remove from MVP authority |
| Rollback manager | non-operational concept | In-memory planning/records only; no git restore/checkpoint restore | Defer |
| Replay engine | non-operational concept | Trace/checkpoint reader; explicit TODO for full replay | Defer |
| Memory | partially wired/scaffolded | MCP memory tools exist when enabled; not part of phase context loop | Defer |
| Dashboard | scaffolded | Data aggregation module; not runtime critical | Defer |
| Team coordinator | non-operational concept | Parallel subagent coordination not used | Defer |
| Autonomous controller | non-operational concept | Watchdog mode not used by runtime | Defer |
| Extra workflows | partially wired labels | Modes accepted, but app always loads feature graph | Defer |

## Corrected MVP

MVP is one deterministic feature workflow that can advance from task creation to
Done only after operational validation and recoverable persistence.

MVP must include:

- Feature workflow only.
- Single authoritative `submit_output` pipeline.
- FSM transition validation.
- Deterministic schema validation before any LLM judgment.
- ToolExecutor-managed validation commands.
- ToolGate enforcement after Coding and Testing.
- SQLite as task/history authority.
- Checkpoint saved after accepted transitions.
- Resume from latest checkpoint after restart or explicit recovery.
- Bounded retry handling for transient tool/model/runtime failures.
- Integration tests that prove acceptance and rejection paths.

MVP must not include:

- Versioned checkpoint chains unless required for latest checkpoint restore.
- Rollback to git state.
- Advanced replay.
- Advanced memory/context injection.
- Dashboards.
- Confidence analytics.
- Multi-agent/team coordination.
- Non-feature workflow templates.
- Enterprise or external integrations.

## Implementation Phases

### Phase 0: Baseline Correction

**Objective:** Make planning reflect operational truth.

| Task | Acceptance |
|---|---|
| Replace module-existence statuses with runtime integration statuses | Docs distinguish file exists, scaffolded, partially wired, integrated, production-ready |
| Remove MVP claims for rollback, replay, memory, dashboard, team coordination | Deferred list is explicit |
| Define one authoritative runtime path | All planning points to `submit_output -> ToolExecutor -> ToolGate -> validation -> checkpoint -> persistence -> recovery` |

### Phase 1: Single Submit Pipeline

**Objective:** Make `submit_output` the only phase-transition authority.

| Task | Acceptance |
|---|---|
| Split submit flow into explicit stages: load task, phase match, budget, schema, judge, tool gate, transition, checkpoint, persistence | Integration test verifies stage ordering |
| Reject any transition that bypasses required validation | Coding output cannot reach Review without configured gate result |
| Persist accepted and rejected phase attempts consistently | Status and history survive restart |
| Remove or ignore unused authority abstractions from MVP flow | No fake authority requirement in acceptance criteria |

### Phase 2: ToolExecutor and ToolGate Enforcement

**Objective:** Make validation authoritative.

| Task | Acceptance |
|---|---|
| Initialize ToolExecutor in app lifespan with only required adapters | Healthcheck result recorded or exposed |
| Initialize ToolGate with MVP gate order | Gate order is deterministic and test-covered |
| Wire Coding/Testing validation through ToolExecutor before phase advancement | Failing lint/type/test blocks transition |
| Keep Specs/Planning free of code gates | Non-code phases are not blocked by missing tool adapters |
| Persist gate results in phase output/history | Recovery/status can explain why a transition failed |

MVP gate order:

```
Coding/Testing: lint -> types -> tests
Review: no tool gate for MVP unless explicitly needed
Other phases: no tool gate
```

### Phase 3: Checkpoint Restore and Bounded Recovery

**Objective:** Make recovery real before adding advanced recovery systems.

| Task | Acceptance |
|---|---|
| Add resume/restore path from latest checkpoint | Restart or recovery returns task to last accepted phase |
| Persist retry counters needed for bounded retries | Retries survive process restart |
| Implement bounded retry around transient tool/model errors | Retry count has hard ceiling and clear terminal status |
| Mark unrecoverable tasks stalled with reason | No infinite loops |
| Add crash/restart integration test | Task can resume after server process restart |

### Phase 4: MVP End-to-End Feature Workflow

**Objective:** One operational deterministic autonomous execution loop.

| Task | Acceptance |
|---|---|
| Execute feature task through Chatting, Specs, Planning, Coding, Review, Testing, Done | End-to-end integration test passes |
| Force a tool-gate failure | Task remains in current phase with actionable failure |
| Force a transient failure | Runtime retries within configured ceiling |
| Force restart after checkpoint | Runtime resumes from latest accepted checkpoint |
| Verify SQLite task authority | Task status/history/checkpoint are consistent |

### Phase 5: Post-MVP Hardening

**Objective:** Improve reliability only after MVP loop is real.

Allowed work:

- Observability coverage for runtime stages.
- Production fail-closed/fail-open policy controls.
- Adapter healthcheck hardening.
- State compaction/backups.
- Additional workflow templates.

Deferred work remains deferred until this phase is complete.

## Critical Blockers

| Blocker | Impact | Resolution |
|---|---|---|
| ToolGate not wired into submit flow | Code can advance without authoritative validation | Wire ToolExecutor + ToolGate before Coding/Testing transition |
| ToolExecutor not initialized in runtime | Validation commands are not governed | Initialize executor and register MVP adapters |
| Checkpoint restore/resume absent | Checkpoints are snapshots, not recovery | Add latest-checkpoint resume path |
| Retry state not persisted | Recovery is not deterministic across restart | Persist retry counters and failure reasons |
| Workflow modes are labels only | Non-feature modes imply false capability | Defer non-feature modes or reject them until wired |
| Documentation overstated readiness | Implementation sequencing is distorted | Keep this roadmap as source of truth |

## Release Readiness Gates

| Gate | MVP Required |
|---|---|
| Feature workflow only | Yes |
| Single submit pipeline | Yes |
| ToolGate blocks failing Coding/Testing output | Yes |
| ToolExecutor owns validation command execution | Yes |
| SQLite task/history authority | Yes |
| Latest checkpoint restore/resume | Yes |
| Bounded retry handling | Yes |
| Full deterministic replay | No |
| Rollback to git state | No |
| Dashboard | No |
| Advanced memory | No |
| Extra workflows | No |

## Current Priority Order

1. Correct runtime status and remove false implementation claims.
2. Refactor `submit_output` into explicit authoritative stages.
3. Initialize and wire ToolExecutor.
4. Initialize and wire ToolGate for Coding/Testing.
5. Persist validation results and rejected attempts.
6. Implement latest checkpoint restore/resume.
7. Add bounded retry handling with persisted counters.
8. Prove one feature workflow end-to-end.

---


# FILE: planning/QUALITY-AND-VALIDATION.md

# Quality and Validation

> Validation plan for proving one operational deterministic feature workflow.
> Tests must prove runtime integration, not module existence.

## 1. Validation Principle

Foundry is not MVP-ready because files exist or unit tests pass. Foundry is
MVP-ready when the authoritative execution path behaves correctly under success,
failure, restart, and recovery.

The path under test is:

```
User Workflow
  -> submit_output
  -> ToolExecutor
  -> ToolGate
  -> validation
  -> checkpoint
  -> persistence
  -> recovery
```

## 2. Required Test Levels

| Level | Purpose | MVP Required |
|---|---|---|
| Unit | Validate small deterministic helpers | Yes |
| Integration | Validate runtime wiring across modules | Yes |
| E2E feature workflow | Validate one complete operational loop | Yes |
| Crash/restart | Validate checkpoint resume | Yes |
| Advanced replay/regression | Reproduce full historical runs | No |
| Chaos/distributed testing | Multi-process or hostile runtime testing | No |

## 3. MVP Integration Tests

| Test | Proves |
|---|---|
| Feature happy path reaches Done | Single submit pipeline can complete |
| Invalid phase rejected | `submit_output` is phase authority |
| Invalid Review branch rejected | FSM transition authority works |
| Specs missing section rejected | Deterministic schema validation blocks transition |
| Coding gate failure rejected | ToolExecutor + ToolGate are authoritative |
| Coding gate pass accepted | Tool validation allows transition |
| Testing gate failure rejected | Validation remains active late in workflow |
| Rejected attempt persisted | Recovery/status can explain failure |
| Checkpoint created after accepted transition | Persistence follows acceptance |
| Restart resumes latest accepted phase | Checkpoint/SQLite recovery works |
| Explicit resume handles checkpoint | `sdlc_resume_task` is operational |
| SQLite/checkpoint mismatch fails explicitly | No hidden state overwrite |
| Transient tool failure retries within ceiling | Bounded retry works |
| Retry exhaustion stalls or rejects without advancing | No infinite loop |
| Chatting cannot silently skip to Done | Early-completion edge is governed |
| Missing/unhealthy Mypy is explicit | Types gate cannot silently pass |

## 4. Validation Ordering

MVP validation order:

```
1. Phase match
2. Budget/retry ceiling
3. FSM target resolution
4. Deterministic schema validation
5. Optional judge
6. ToolExecutor validation commands for Coding/Testing
7. ToolGate fail-fast decision
8. Persistence/checkpoint on accepted transition
```

Tool validation must run before phase advancement. Checkpointing must run only
after accepted transitions.

## 5. Schema Requirements

| Phase | MVP Rule |
|---|---|
| Chatting | Non-empty clarification |
| Specs | `## Requirements`, `## Scope`, `## Constraints` |
| Planning | `## Implementation Plan`, `## File Changes`, `## Risks` |
| Coding | References modified files and passes tool gates |
| Review | `## Issues Found`, `## Severity`, `## Must Fix` |
| Testing | `## Test Results`, `## Coverage`, `## Failed` and passes tool gates |
| Done | Completion summary |

## 6. Tool Validation Requirements

For MVP, Coding and Testing require:

```
lint -> types -> tests
```

Acceptance:

- lint/type/test commands are executed by ToolExecutor;
- ToolGate evaluates the normalized results;
- first required failure blocks transition;
- result payload is persisted;
- missing required adapter is explicit failure or explicit unsupported skip, not silent pass.
- ToolExecutor payload contains `task_id`, `phase`, workspace-root `path`, and
  `timeout_s`.
- ToolExecutor results map deterministically into ToolGate pass/fail,
  transient, unsupported, or terminal adapter failure.

## 7. Recovery Requirements

Recovery tests must prove:

- accepted transition writes SQLite task update and latest checkpoint;
- rejected transition does not overwrite current phase;
- process restart does not lose accepted history;
- explicit `sdlc_resume_task(task_id)` can restore or reconcile latest checkpoint
  when recovery is invoked;
- disagreement between SQLite and checkpoint is reported explicitly.

Versioned replay, rollback, and restore points are post-MVP and are not required
for this validation plan.

## 8. Reliability Targets

| Target | MVP Requirement |
|---|---|
| No hidden phase advancement | Every advancement goes through `submit_output` |
| No unvalidated code acceptance | Coding/Testing blocked without passing gate |
| No infinite retry | Retry ceiling enforced and persisted |
| No lost accepted phase | Latest accepted state recoverable after restart |
| No fake workflow support | Unsupported modes rejected or clearly deferred |
| No silent early completion | `Chatting -> Done` is disabled or explicitly governed |

## 9. Current Test Gaps

Existing tests prove parts of the MCP server and individual modules. They do not
yet prove the corrected MVP because they do not require:

- ToolExecutor in the submit path;
- ToolGate blocking Coding/Testing;
- persisted rejected attempts;
- latest checkpoint restore/resume;
- bounded retry state after restart;
- feature-only mode truth.

These gaps are P0/P1 until closed.

## 10. Production Readiness Gates

Production readiness is after MVP and requires:

- stage-level tracing for submit pipeline;
- healthcheck reporting for required adapters;
- configurable judge fail-open/fail-closed policy;
- persistent recovery state;
- backup/compaction strategy for SQLite/checkpoints;
- security review of shell/tool execution.

Dashboards, advanced memory, multi-agent coordination, replay analytics, and
enterprise integrations do not affect MVP acceptance.

---


# FILE: planning/README.md

# Foundry Implementation Program

> Authoritative execution blueprint for the Foundry runtime integration effort.

This planning system now treats the adversarial architecture audit as the
baseline. A file existing is not implementation. A module passing unit tests is
not runtime readiness. A subsystem is only implemented when it is wired into the
authoritative execution path and verified end-to-end.

## Authoritative Runtime Path

All near-term work must strengthen one operational loop:

```
User Workflow
  -> submit_output
  -> ToolExecutor
  -> ToolGate
  -> validation
  -> checkpoint
  -> persistence
  -> recovery
```

The architecture remains:

```
User Workflows -> Orchestration Runtime -> Execution Runtime -> Tool Gateway -> MCP Ecosystem
```

Do not add subsystems, agent layers, workflow families, dashboards, memory
systems, or speculative orchestration until this loop is operational.

## Navigation

| Document | Role |
|---|---|
| `MASTER-ROADMAP.md` | Current status, MVP boundary, implementation phases, priorities |
| `RUNTIME-SPEC.md` | Authoritative runtime contract and operational semantics |
| `TOOLING-AND-WORKFLOWS-SPEC.md` | Tool execution, validation gate, and feature workflow requirements |
| `DEPENDENCY-GRAPH.md` | Integration dependency order, blockers, deferred systems |
| `QUALITY-AND-VALIDATION.md` | Acceptance tests and readiness gates |
| `execution/` | Concrete phase-by-phase implementation tasks and MVP completion gates |

## Status Legend

| Status | Meaning |
|---|---|
| `file exists` | Code file/module exists, but is not necessarily used |
| `scaffolded` | Local API exists and may have unit tests; not on runtime path |
| `partially wired` | Called by runtime, but missing critical integration or recovery semantics |
| `operationally integrated` | On authoritative runtime path and covered by integration tests |
| `production-ready` | Operational, failure-tested, observable, recoverable, and bounded |
| `deferred` | Explicitly out of MVP scope |
| `non-operational concept` | Documentation or code shape exists, but no useful runtime behavior |

## Priority System

| Priority | Meaning |
|---|---|
| P0 | Blocks the single deterministic execution loop |
| P1 | Required for MVP reliability |
| P2 | Required after MVP before production use |
| P3 | Deferred enhancement |
| PX | Removed from current implementation program |

## MVP Boundary

MVP includes only:

- feature workflow
- deterministic FSM
- single submit pipeline
- authoritative validation gate
- ToolExecutor integration
- ToolGate enforcement
- checkpoint restore/resume
- bounded retry handling
- SQLite task authority
- recovery correctness

MVP explicitly excludes:

- distributed execution
- advanced memory
- dashboards
- multi-agent systems beyond optional judge/debate internals
- autonomous controllers
- advanced replay
- confidence analytics
- enterprise integrations

## Implementation Phases

```
Phase 0 [NOW]:    Baseline correction and status truth
Phase 1 [NOW]:    Single authoritative submit pipeline
Phase 2 [NEXT]:   ToolExecutor + ToolGate validation enforcement
Phase 3 [NEXT]:   Checkpoint restore/resume + bounded retry handling
Phase 4 [MVP]:    One feature workflow validated end-to-end
Phase 5 [POST]:   Hardening, observability, and production reliability
Phase 6 [DEFER]:  Memory, dashboards, replay, extra workflows, integrations
```

Any roadmap item that does not improve the authoritative runtime path is
deferred until after Phase 4.

---


# FILE: planning/RUNTIME-SPEC.md

# Runtime Specification

> Authoritative runtime contract for building one operational deterministic
> feature workflow. This spec intentionally excludes speculative systems and
> module-existence claims.

## 1. Runtime Baseline

Foundry currently has a real MCP server, task lifecycle tools, SQLite-backed
task storage, a feature phase graph, basic phase advancement, schema checks
through the judge path, optional judge/debate calls, write queue persistence,
and latest-checkpoint writes.

Foundry does not yet have an operational autonomous execution loop because the
submit path does not enforce tool validation, recovery, resume, bounded retry,
or governed tool execution.

## 2. Authoritative Execution Path

The runtime path for MVP is:

```
User Workflow
  -> sdlc_create_task
  -> sdlc_get_next_action
  -> sdlc_submit_output
  -> deterministic validation
  -> optional judge
  -> ToolExecutor
  -> ToolGate
  -> FSM transition
  -> checkpoint
  -> SQLite persistence
  -> sdlc_resume_task
```

No subsystem is MVP-critical unless it participates in this path.

## 3. Submit Pipeline Contract

`sdlc_submit_output` is the single phase transition authority. The target MVP
pipeline is:

```
submit_output(task_id, phase, output, next_phase?):
  1. Load task from SQLite.
  2. Reject if task is missing, done, cancelled, or stalled.
  3. Reject if submitted phase does not equal task.current_phase.
  4. Check minimal budget/retry limits.
  5. Resolve candidate next phase through OrchestratorFSM.
     - For normal feature tasks, `Chatting -> Done` is rejected unless an
       explicit early-completion policy marks and persists the task as complete.
  6. Run deterministic schema validation for the submitted phase.
  7. Run judge only if configured and deterministic validation passed.
  8. For Coding/Testing, execute validation commands through ToolExecutor.
  9. Evaluate ToolGate result in deterministic order.
 10. If validation fails, persist rejected attempt and keep current phase.
 11. If validation passes, append accepted phase record.
 12. Advance task.current_phase to the resolved phase.
 13. Persist task update, phase output, validation result, and checkpoint.
 14. Return accepted result with next_phase and validation summary.
```

Rejected attempts are runtime events, not invisible failures. They must be
persisted enough for status, retry, and recovery decisions.

## 4. MVP Invariants

| Invariant | Required Enforcement |
|---|---|
| SQLite is task authority | All task status/history/current phase reads come from `SqliteStore` |
| `submit_output` is transition authority | No phase advancement outside the submit pipeline |
| FSM validates transitions | `OrchestratorFSM` resolves and rejects invalid next phases |
| Deterministic validation precedes LLM judgment | Schema checks run before judge |
| Tool validation is authoritative for code phases | Coding/Testing cannot advance unless ToolGate passes |
| Tool execution is governed | Validation commands run through ToolExecutor |
| Checkpoint follows accepted transition | Accepted transition writes latest checkpoint |
| Rejection does not advance phase | Failed validation keeps task in current phase |
| Retry is bounded | Transient failures have persisted retry counters and hard ceilings |
| Recovery resumes from persisted state | Restart/recovery reconstructs task from SQLite/checkpoint |

The existing `Chatting -> Done` graph edge is not a normal MVP shortcut. It is
either disabled for feature tasks or guarded by an explicit early-completion
decision with persisted reason and tests.

## 5. Operational Status by Runtime Concern

| Concern | Current Status | MVP Required Change |
|---|---|---|
| Task creation | operationally integrated | Keep |
| Feature FSM | operationally integrated | Keep |
| Phase submit | partially wired | Refactor into explicit staged pipeline |
| Schema validation | partially wired | Make deterministic stage explicit |
| Judge | partially wired | Keep bounded and optional/fail policy explicit |
| Debate | partially wired | Defer from MVP unless already harmless |
| ToolExecutor | scaffolded | Initialize and route validation calls through it |
| ToolGate | scaffolded | Enforce Coding/Testing gate before transition |
| Checkpoint write | partially wired | Keep latest checkpoint and add restore/resume |
| Enhanced checkpoints | scaffolded | Defer versioned chains |
| Recovery | scaffolded | Implement latest-checkpoint resume and stalled status |
| Retry policy | scaffolded | Implement minimal bounded retry in submit path |
| Rollback | non-operational concept | Defer |
| Replay | non-operational concept | Defer |
| Memory | partially wired/scaffolded | Defer phase-context injection |
| Dashboard | scaffolded | Defer |

## 6. Orchestration Boundary

The Orchestration Runtime owns:

- task phase sequencing
- next-phase resolution
- validation ordering
- retry/recovery decisions
- acceptance/rejection outcome

It must not own:

- direct shell execution
- direct MCP/tool execution
- dashboard presentation
- memory analytics
- speculative parallel team coordination

The Execution Runtime owns:

- MCP tool handlers
- ToolExecutor initialization
- ToolGate execution and result shaping
- persistence calls through WriteQueue and SQLite
- checkpoint/resume mechanics
- minimal `sdlc_resume_task(task_id)` entrypoint if it is not already exposed

## 7. Tool Validation Contract

For MVP:

| Phase | Tool Gate |
|---|---|
| Chatting | none |
| Specs | none |
| Planning | none |
| Coding | lint -> types -> tests |
| Review | none |
| Testing | lint -> types -> tests |
| Done | none |

Rules:

- Tool commands are executed only by ToolExecutor.
- ToolGate receives normalized ToolExecutor results.
- ToolGate fails fast in configured order.
- A failed gate persists result and blocks transition.
- Missing required adapters fail closed for Coding/Testing.
- Optional tools are not part of MVP acceptance.

MVP ToolExecutor payload:

```python
{
    "task_id": task_id,
    "phase": phase,
    "path": workspace_path,
    "timeout_s": 30,
}
```

`path` is the workspace root for MVP. Changed-file targeting is post-MVP.

ToolResult to GateResult mapping:

| ToolExecutor result | ToolGate result |
|---|---|
| exit `0` and `passed=True` | pass |
| nonzero exit or `passed=False` | fail |
| timeout/process execution error | transient ToolExecutor failure |
| missing MVP adapter | fail/unsupported |
| malformed adapter output | terminal adapter contract failure |

Mypy policy: required if registered and healthy. If unavailable in local
test/dev environments, return explicit unsupported/failed result; never silently
pass the `types` gate.

## 8. State and Recovery Contract

SQLite is the authoritative task store for MVP. Checkpoint files are recovery
snapshots, not an alternate source of truth during normal execution.

Checkpoint behavior:

- Write one latest checkpoint after each accepted transition.
- Include task_id, current phase, accepted history, iteration count, and enough
  validation metadata to explain the last accepted state.
- Normal status reads load latest task from SQLite.
- Explicit resume is performed by `sdlc_resume_task(task_id)`.
- Startup may detect inconsistency, but must not silently mutate task state.

Recovery behavior:

- If SQLite task exists and checkpoint exists, confirm they are compatible.
- If task state is missing but checkpoint exists, restore task from checkpoint.
- If both exist but disagree, return an explicit recovery error or repair result;
  do not silently choose a divergent state.
- If validation/retry ceilings are exhausted, mark task `stalled` with reason.

Versioned checkpoint chains, restore points, git rollback, and deterministic
replay are post-MVP.

## 9. Retry Contract

MVP retry handling is bounded and simple:

- Retry transient ToolExecutor failures up to configured ceiling.
- Retry transient judge/model failures only if policy allows.
- Do not retry deterministic schema failures.
- Do not retry ToolGate failures caused by user code/test failure.
- Do not retry phase mismatches, missing MVP adapters, checkpoint corruption, or
  SQLite/checkpoint mismatches as transient failures.
- Persist retry count and last failure reason.
- On exhaustion, keep phase unchanged and return a terminal/stalled result.

Five-level escalation, replanning, rollback, and replay are deferred until this
minimal retry loop works.

## 10. Acceptance Criteria

MVP runtime is accepted only when all are true:

- A feature task can complete through all phases using the single submit path.
- Coding/Testing transitions are blocked by failing ToolGate results.
- Validation tools are executed through ToolExecutor.
- Rejected attempts are persisted and visible in task status/history.
- Checkpoints are written after accepted transitions.
- Latest checkpoint restore/resume works after process restart.
- Transient failures retry within a hard ceiling.
- Exhausted retries mark task stalled or return a non-advancing terminal failure.
- Non-feature workflow modes are either rejected or explicitly marked unsupported.

## 11. Deferred Systems

Deferred from MVP:

- distributed execution
- advanced memory
- dashboards
- team/multi-agent coordination
- autonomous controller modes
- advanced replay
- confidence analytics
- rollback to git state
- enterprise integrations
- non-feature workflows
- vector databases or semantic memory

These systems may remain as files, but they are not implementation priorities and
must not appear in MVP acceptance criteria.

---


# FILE: planning/TOOLING-AND-WORKFLOWS-SPEC.md

# Tooling and Workflows Specification

> Authoritative spec for the MVP tool execution path and the single supported
> feature workflow.

## 1. Tooling Baseline

Current reality:

- ToolAdapter protocol exists.
- ToolExecutor exists as a module with timeout/retry/normalization behavior.
- ToolGate exists as a sequence evaluator.
- Several adapters exist as files.
- The runtime does not yet initialize ToolExecutor/ToolGate as part of the
  authoritative submit path.
- Coding and Testing can currently advance without tool validation.

MVP goal:

```
submit_output(Coding/Testing)
  -> ToolExecutor executes required validation adapters
  -> ToolGate evaluates results in deterministic order
  -> failed gate blocks phase advancement
  -> accepted gate result is persisted with phase output
```

## 2. MVP Tool Boundary

Only these tool capabilities are MVP:

| Capability | Purpose | Required |
|---|---|---|
| lint | Catch syntax/style errors | Yes |
| types | Catch type/interface errors where configured | Yes if registered and healthy; otherwise explicit unsupported/failed result |
| tests | Verify behavioral correctness | Yes |

Deferred from MVP:

- coverage
- security scanning
- benchmarks
- tree-sitter/code graph
- graphify
- GitHub PR operations
- Docker/sandboxed execution
- external MCP routing/fallback beyond local validation tools

## 3. ToolExecutor Contract

ToolExecutor must:

- own all validation command execution;
- enforce timeouts;
- normalize adapter output into a stable result shape;
- classify transient versus terminal execution failures;
- retry only transient execution failures within a hard ceiling;
- expose healthcheck status for required adapters.

MVP adapter payload:

```python
{
    "task_id": task_id,
    "phase": phase,
    "path": workspace_path,
    "timeout_s": 30,
}
```

`path` is the workspace root for MVP. Changed-file targeting is deferred.

ToolExecutor must not:

- decide phase transitions;
- mutate task state directly;
- bypass ToolGate;
- run optional/deferred tools in the MVP path.

## 4. ToolGate Contract

MVP gate order:

```
Coding:  lint -> types -> tests
Testing: lint -> types -> tests
```

All other phases have no tool gate in MVP.

Rules:

- Gate order is deterministic.
- First failing required gate stops the sequence.
- Missing required adapter fails closed unless the phase policy marks it optional.
- Gate output is persisted for accepted and rejected submissions.
- Gate failure keeps the task in the same phase.
- ToolGate receives ToolExecutor results; it does not run tools itself.
- Missing or unhealthy Mypy must be explicit unsupported/failed. It cannot be
  skipped and counted as a passing `types` gate.

Result mapping:

| ToolExecutor result | ToolGate result |
|---|---|
| exit `0` and `passed=True` | pass |
| nonzero exit or `passed=False` | fail |
| timeout/process execution error | transient execution failure |
| missing MVP adapter | fail/unsupported |
| malformed adapter output | terminal adapter contract failure |

## 5. Runtime Wiring Requirements

| Wiring Point | Required Behavior |
|---|---|
| `runtime/app.py` lifespan | Initialize MVP adapters, ToolExecutor, ToolGate |
| `SDLCAppContext` | Carry executor/gate into phase tools |
| `tools/phase.py::submit_output` | Invoke validation before accepted transition for Coding/Testing |
| `WriteQueue` payloads | Persist validation summary and rejected attempts |
| `sdlc_get_status` | Expose current phase, status, and latest failure enough for recovery |
| `sdlc_resume_task` | Explicit latest-checkpoint resume/reconciliation |

## 6. Feature Workflow Only

MVP supports only:

```
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
                         ^                 |
                         +-- Review -> Coding
```

Non-feature workflows are deferred until the feature loop is operational.

The existing `Chatting -> Done` edge is not a normal feature-task shortcut. It
must be disabled or guarded by explicit early-completion policy with persisted
reason and tests.

Until mode-specific graph selection is implemented, `sdlc_create_task` should
either:

- accept only `mode="feature"`, or
- clearly return an unsupported-mode error for other modes.

Accepting non-feature modes while always loading the feature graph is not
allowed for MVP readiness.

## 7. Workflow Acceptance Criteria

A feature workflow is operational only when:

- all phases can be reached through `submit_output`;
- invalid phase submissions are rejected;
- invalid Review branch targets are rejected;
- schema-invalid Specs/Planning/Review/Testing outputs are rejected;
- Coding/Testing cannot advance when lint/type/test validation fails;
- Coding/Testing can advance when validation passes;
- accepted phase output, validation result, and checkpoint are persisted;
- rejected attempts do not advance phase and remain visible;
- process restart can resume from latest accepted state.
- explicit `sdlc_resume_task(task_id)` can reconcile/restore latest checkpoint
  without silently overwriting SQLite/checkpoint mismatches.

## 8. Deferred Workflow Work

Deferred:

- bugfix, refactor, research, docs, feature harvesting workflows;
- workflow-specific budgets;
- workflow-specific model routing;
- workflow-specific gate policies beyond feature;
- context harvesting as a pre-spec phase;
- review debate as a mandatory workflow stage.

These may remain as graph files, but graph existence does not imply workflow
support.

---


