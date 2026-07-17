# FILE: references/glossary.md

# Glossary

| Term | Meaning |
|---|---|
| Authoritative submit path | `submit_output -> ToolExecutor -> ToolGate -> validation -> checkpoint -> persistence -> recovery` |
| Feature workflow | The only MVP workflow: Chatting, Specs, Planning, Coding, Review, Testing, Done |
| SQLite authority | Rule that task state lives in SQLite, not checkpoints or JSON state files |
| ToolExecutor | Runtime-owned component that executes validation commands |
| ToolGate | Runtime-owned component that evaluates lint/type/test gate results |
| Latest checkpoint | Most recent accepted-state recovery snapshot |
| Resume | Explicit latest-checkpoint reconciliation via `sdlc_resume_task(task_id)` |
| File exists | Code file is present, but no operational claim is made |
| Scaffolded | API/module exists but is not part of the runtime path |
| Partially wired | Runtime initializes or calls part of a subsystem |
| Operationally integrated | Runtime depends on the subsystem and tests cover it |
| Production-ready | Operational, failure-tested, observable, bounded, and documented |
| Deferred | Explicitly outside MVP |

## Deferred Terms

Rollback, deterministic replay, distributed execution, dashboards, vector memory,
multi-agent coordination, enterprise integrations, and autonomous controllers
are post-MVP unless a later roadmap explicitly promotes them.

---


# FILE: references/runtime-invariants.md

# Runtime Invariants

This reference is MVP-scoped. It describes the invariants required for the
first operational Foundry runtime, not the larger deferred architecture.

Authoritative execution path:

```text
User Workflow
  -> submit_output
  -> ToolExecutor
  -> ToolGate
  -> validation
  -> checkpoint
  -> SQLite persistence
  -> recovery/resume
```

## I1: SQLite Is Task Authority

Task status, current phase, phase history, accepted outputs, retry counters, and
checkpoint metadata are authoritative only when persisted through `SqliteStore`
and the write queue.

`StateManager` files, checkpoint files, traces, and in-memory objects are not
competing authorities for MVP.

Verification: restart the runtime and confirm task state is reconstructed from
SQLite, with checkpoint files used only for explicit recovery/reconciliation.

## I2: One Feature FSM

MVP execution uses only the `feature` workflow:

```text
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
```

The existing `Chatting -> Done` edge is not a normal feature-task shortcut. It
must either be disabled for normal feature runs or accepted only by an explicit
early-completion policy that records why the task did not need the full graph.

Verification: a normal feature task cannot skip Specs, Planning, Coding, Review,
or Testing through accidental phase selection.

## I3: Submit Is The Only Phase-Mutation Path

No subsystem may advance a task phase except the authoritative submit pipeline.
Validators, tool adapters, checkpoints, and recovery helpers may report facts;
they do not decide accepted phase transitions independently.

Verification: search for direct phase writes outside `submit_output` and its
single persistence helper path.

## I4: Validation Precedes State Mutation

Accepted phase changes happen only after deterministic checks pass:

1. task exists and is active;
2. submitted phase matches current phase;
3. FSM transition is valid;
4. required schema/phase checks pass;
5. judge/debate checks pass where configured;
6. Coding/Testing ToolGate passes;
7. accepted output, next phase, history, and checkpoint metadata persist.

Rejected submissions may persist rejection history, but must not persist accepted
phase advancement or accepted checkpoint state.

## I5: ToolExecutor Owns Command Execution

Coding and Testing validation commands run through one runtime-owned
`ToolExecutor`. The submit pipeline must not shell out around it.

MVP adapter payload:

```python
{
    "task_id": task_id,
    "phase": phase,
    "path": workspace_path,
    "timeout_s": 30,
}
```

`path` is the workspace root for MVP. Changed-file targeting is post-MVP.

## I6: ToolGate Owns Code-Phase Acceptance

For Coding and Testing, the deterministic MVP gate order is:

```text
lint -> types -> tests
```

Gate mapping:

| Gate | Adapter |
|---|---|
| `lint` | Ruff |
| `types` | Mypy |
| `tests` | Pytest |

Mypy is required if registered and healthy. If unavailable in local test/dev
environments, the runtime must return an explicit unsupported or failed gate
result. Silent pass is forbidden.

## I7: Checkpoints Are Recovery Inputs, Not Task Authority

Accepted submissions write a latest checkpoint after validation succeeds.
Checkpoint restore is explicit and bounded:

- normal reads use SQLite;
- `sdlc_resume_task(task_id)` may reconcile/restore from the latest checkpoint;
- missing checkpoint returns an explicit not-recoverable result;
- corrupt checkpoint returns an explicit recovery failure;
- SQLite/checkpoint mismatch is reported, not silently overwritten.

Versioned checkpoint chains, rollback, and deterministic replay are deferred.

## I8: Retry Is Bounded And Narrow

Retries are allowed only for transient runtime failures such as timeout,
adapter process error, temporary unavailable tool, or interrupted persistence.

Validation failures from user output, lint/type/test failures, schema failures,
phase mismatches, budget exhaustion, and checkpoint corruption are terminal for
that submission. Retrying them without new user/model output would only hide the
real failure.

## I9: Writes Are Ordered And Atomic

All task, phase-output, rejection, and checkpoint metadata writes must go through
the write queue and SQLite transaction boundaries. A crash may lose an
unaccepted attempt, but it must not create a half-advanced accepted phase.

Verification: crash after validation but before checkpoint write and confirm the
task resumes from the last fully accepted persisted state.

## I10: Deferred Systems Cannot Be Runtime Dependencies

MVP must not require:

- distributed execution;
- advanced replay;
- git rollback;
- dashboards;
- vector/advanced memory;
- multi-agent coordination;
- autonomous controllers;
- enterprise integrations.

Files for these concepts may exist, but they are non-operational unless wired
into the authoritative runtime path and covered by integration tests.

---


# FILE: references/schemas-and-contracts.md

# Schemas and Contracts

> All Pydantic data models, enums, file formats, and serialization contracts — verified against `sdlc/models.py` and `sdlc/exceptions.py`.

---

## Core Enums

### TaskStatus

```python
class TaskStatus(StrEnum):
    ACTIVE    = "active"
    CANCELLED = "cancelled"
    DONE      = "done"
    STALLED   = "stalled"
```

### PhaseStatus

```python
class PhaseStatus(StrEnum):
    PENDING     = "pending"
    IN_PROGRESS = "in_progress"
    SUBMITTED   = "submitted"
    ACCEPTED    = "accepted"
    REJECTED    = "rejected"
    SKIPPED     = "skipped"
```

### DecisionAction

```python
class DecisionAction(StrEnum):
    PROCEED  = "proceed"
    RETRY    = "retry"
    ABORT    = "abort"
    ESCALATE = "escalate"
```

### FailureType

```python
class FailureType(StrEnum):
    RETRYABLE_MODEL       = "model_timeout"
    RETRYABLE_INFRA       = "infra_transient"
    RETRYABLE_DEBATE      = "debate_timeout"
    TERMINAL_VALIDATION   = "validation_failed"
    TERMINAL_PHASE        = "phase_mismatch"
    TERMINAL_SANDBOX      = "sandbox_violation"
    TERMINAL_DEPENDENCY   = "dependency_gone"
    TERMINAL_CONSENSUS    = "consensus_stalemate"
    ORCHESTRATION_CANCELLED = "cancelled"
    ORCHESTRATION_LIMIT   = "limit_reached"
    ORCHESTRATION_GATE    = "gate_blocked"
```

### SymbolKind

```python
class SymbolKind(StrEnum):
    MODULE     = "module"
    CLASS      = "class"
    FUNCTION   = "function"
    METHOD     = "method"
    VARIABLE   = "variable"
    CONSTANT   = "constant"
    IMPORT     = "import"
    INTERFACE  = "interface"
    TYPE_ALIAS = "type_alias"
    UNKNOWN    = "unknown"
```

### DebateAgentRole

```python
class DebateAgentRole(StrEnum):
    SPECS     = "specs"
    PLANNING  = "planning"
    CODING    = "coding"
    REVIEW    = "review"
    TESTING   = "testing"
    CONSENSUS = "consensus"
```

### ToolCapability

```python
class ToolCapability(StrEnum):
    LINT       = "lint"
    TYPING     = "typing"
    TESTING    = "testing"
    CODE_GRAPH = "code_graph"
    SANDBOX    = "sandbox"
    VERSIONING = "versioning"
    WORKFLOW   = "workflow"
```

---

## Core Models

### Task

```python
class Task(BaseModel):
    task_id: str
    description: str
    mode: str = "feature"
    status: TaskStatus = TaskStatus.ACTIVE
    current_phase: str = "Chatting"
    history: list[PhaseRecord] = []
    iteration_count: int = 0
    budget: BudgetPolicy = BudgetPolicy()
    snapshot: ExecutionSnapshot | None = None
    locked_prompts: dict[str, str] = {}
    created_at: datetime = _utc_now()
    updated_at: datetime = _utc_now()
    requires_approval: bool = False
```

### PhaseRecord

```python
class PhaseRecord(BaseModel):
    phase: str
    status: PhaseStatus = PhaseStatus.PENDING
    output: str | None = None
    model_used: str | None = None
    token_estimate: int | None = None
    duration_ms: int | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    lineage: list[dict[str, Any]] | None = None
    iteration_count: int = 0
```

### JudgeVerdict

```python
class JudgeVerdict(BaseModel):
    passed: bool
    reason: str
    issues: list[str] = []
    severity: str = "info"     # "info" | "warning" | "error" | "critical"
```

### Decision

```python
class Decision(BaseModel):
    action: DecisionAction
    reason: str
    retry_after_s: int | None = None
    failure_type: FailureType | None = None
```

### BudgetPolicy

```python
class BudgetPolicy(BaseModel):
    max_total_tokens: int = 100_000
    max_review_cycles: int = 8
    max_debate_rounds: int = 3
    max_runtime_minutes: int = 60
    fallback_depth: int = 2
    max_debate_budget_tokens: int = 15_000
    memory_enabled: bool = False
```

### Checkpoint

```python
class Checkpoint(BaseModel):
    task_id: str
    phase: str
    history: list[PhaseRecord]
    iteration_count: int
    adapter_states: dict[str, Any] = {}
    created_at: datetime = _utc_now()
    snapshot: ExecutionSnapshot | None = None
    debate_active: list[str] = []
```

### ExecutionSnapshot

```python
class ExecutionSnapshot(BaseModel):
    snapshot_id: str
    created_at: datetime
    graph_template: str
    graph_hash: str
    prompt_hashes: dict[str, str]
    model_routing_hash: str
    judge_schema_hash: str | None = None
    adapter_versions: dict[str, str] = {}
    ollama_models: dict[str, str] = {}
```

### WriteOp

```python
class WriteOp(BaseModel):
    target: str              # "task", "phase", "checkpoint", "memory"
    action: str              # "create", "update", "save"
    payload: dict[str, Any]
    source_span: str | None = None
```

---

## Indexing Models

### FileIndex

```python
class FileIndex(BaseModel):
    path: str
    language: str = "unknown"
    symbols: list[CodeSymbol] = []
    imports: list[ImportInfo] = []
    mtime: float = 0.0
    sha256: str = ""
    size_bytes: int = 0
    indexed_at: str = ""
```

### CodeSymbol

```python
class CodeSymbol(BaseModel):
    name: str
    kind: SymbolKind = SymbolKind.UNKNOWN
    file_path: str
    start_line: int = 0
    end_line: int = 0
    parent: str | None = None
    docstring: str | None = None
    metadata: dict[str, Any] = {}
```

### ImportInfo

```python
class ImportInfo(BaseModel):
    source: str
    alias: str | None = None
    file_path: str
    line: int = 0
    is_relative: bool = False
```

### DependencyGraph

```python
class DependencyGraph(BaseModel):
    files: dict[str, FileIndex] = {}
    import_edges: dict[str, list[str]] = {}
    dependents: dict[str, list[str]] = {}
    indexed_at: str = ""
    file_count: int = 0
    symbol_count: int = 0
```

### ContextChunk

```python
class ContextChunk(BaseModel):
    file_path: str
    language: str = "unknown"
    content: str
    start_line: int = 0
    end_line: int = 0
    symbol_name: str | None = None
    symbol_kind: str | None = None
    relevance_score: float = 0.0
```

### IndexConfig

```python
class IndexConfig(BaseModel):
    enabled: bool = True
    max_files: int = 5000
    max_file_size_kb: int = 512
    include_patterns: list[str] = ["*.py", "*.js", "*.ts", "*.jsx", "*.tsx",
                                    "*.rs", "*.go", "*.java", "*.yaml", "*.yml",
                                    "*.json", "*.md"]
    exclude_patterns: list[str] = ["*.pyc", "__pycache__/*", ".git/*",
                                    "node_modules/*", ".pixi/*", ".venv/*",
                                    "data/*", ".opencode/*"]
    incremental: bool = True
    chunk_size_lines: int = 50
    context_file_count: int = 10
    context_chunk_count: int = 20
```

---

## Debate Models

### DebateAgentConfig

```python
class DebateAgentConfig(BaseModel):
    role: DebateAgentRole
    model: str = "qwen3:8b"
    system_prompt: str = ""
    temperature: float = 0.7
    max_tokens: int = 1024
```

### DebateRound

```python
class DebateRound(BaseModel):
    round_number: int
    responses: dict[str, str] = {}
    previous_responses: dict[str, str] = {}
    started_at: str = ""
    completed_at: str = ""
```

### DebateTranscript

```python
class DebateTranscript(BaseModel):
    task_id: str
    phase: str
    output_preview: str = ""
    rounds: list[DebateRound] = []
    consensus: ConsensusResult | None = None
    total_tokens_estimate: int = 0
```

### ConsensusResult

```python
class ConsensusResult(BaseModel):
    reached: bool = False
    passed: bool = False
    reason: str = ""
    disagreement_areas: list[str] = []
    round_count: int = 0
    agent_verdicts: dict[str, bool] = {}
    minority_reports: list[MinorityReport] = []
    collapse_signal: CollapseSignal = CollapseSignal()
    residual_objections: list[str] = []
```

### MinorityReport

```python
class MinorityReport(BaseModel):
    agent_role: str
    objection: str
    round_number: int
    severity: str = "info"
```

### CollapseSignal

```python
class CollapseSignal(BaseModel):
    detected: bool = False
    confidence: float = 0.0
    reason: str = ""
```

### Engram

```python
class Engram(BaseModel):
    engram_id: str
    task_id: str
    phase: str
    content: str
    tags: list[str] = []
    source: str = "unknown"
    importance: float = 0.5
    created_at: str = ""
    metadata: dict[str, Any] = {}
```

---

## Exception Hierarchy

Source: `sdlc/exceptions.py`

```python
class SDLCError(Exception):            # Base — accepts failure_type: str, details: dict
class ConfigError(SDLCError): ...      # Configuration loading or validation
class StoreError(SDLCError): ...       # Persistence layer
class PhaseError(SDLCError): ...       # Phase transition or validation
class ToolError(SDLCError): ...        # Tool adapter execution
class PolicyError(SDLCError): ...      # Execution policy decisions
class CheckpointError(SDLCError): ...  # Checkpoint save/restore
class SandboxError(SDLCError): ...     # Sandbox execution isolation
class DebateError(SDLCError): ...      # Debate runtime or consensus
class JudgeError(SDLCError): ...       # Judge evaluation
class ModelError(SDLCError): ...       # Model routing or inference
class CodeGraphError(SDLCError): ...   # Code graph / AST parsing
```

---


# FILE: references/state-machines.md

# State Machines

This file is the MVP state-machine reference. It intentionally excludes
post-MVP replay, rollback, multi-workflow, and debate-state diagrams.

## Task Lifecycle

```mermaid
stateDiagram-v2
    [*] --> active : sdlc_create_task
    active --> active : submit_output rejected
    active --> done : Done accepted
    active --> stalled : budget/retry ceiling or unrecoverable failure
    active --> cancelled : explicit cancel
    done --> [*]
    stalled --> [*]
    cancelled --> [*]
```

| State | Meaning | Terminal |
|---|---|---|
| `active` | Task can accept submissions for its current phase | No |
| `done` | Feature workflow reached accepted Done | Yes |
| `stalled` | Runtime cannot proceed without user intervention | Yes |
| `cancelled` | User cancelled the task | Yes |

## Feature Phase FSM

MVP supports one workflow:

```mermaid
stateDiagram-v2
    [*] --> Chatting
    Chatting --> Specs : accepted
    Specs --> Planning : accepted
    Planning --> Coding : accepted
    Coding --> Review : ToolGate accepted
    Review --> Coding : review rejected
    Review --> Testing : accepted
    Testing --> Done : ToolGate accepted
    Done --> [*]
```

The source graph may contain `Chatting -> Done`. For MVP this edge is not a
normal feature-task path. It must be disabled for normal feature work or guarded
by an explicit early-completion decision that is persisted and tested.

Other YAML graph templates are not MVP execution paths.

## Submit Pipeline FSM

```mermaid
stateDiagram-v2
    [*] --> LoadTask
    LoadTask --> Reject : missing/inactive task
    LoadTask --> CheckPhase
    CheckPhase --> Reject : phase mismatch
    CheckPhase --> CheckSchema
    CheckSchema --> Reject : invalid output
    CheckSchema --> OptionalJudge
    OptionalJudge --> Reject : judge/debate rejected
    OptionalJudge --> ToolGateCheck : Coding or Testing
    OptionalJudge --> PersistAccepted : other phase
    ToolGateCheck --> Reject : gate failed
    ToolGateCheck --> PersistAccepted : gate passed
    PersistAccepted --> WriteCheckpoint
    WriteCheckpoint --> Done
    Reject --> Done
    Done --> [*]
```

Rejected attempts may be recorded, but rejected attempts do not advance phase or
write accepted checkpoints.

## ToolGate FSM

```mermaid
stateDiagram-v2
    [*] --> Lint
    Lint --> Types : passed
    Lint --> Failed : failed
    Types --> Tests : passed
    Types --> Failed : failed or unsupported
    Tests --> Passed : passed
    Tests --> Failed : failed
    Passed --> [*]
    Failed --> [*]
```

The ToolExecutor runs commands. ToolGate evaluates normalized command results.

## Recovery/Resume FSM

```mermaid
stateDiagram-v2
    [*] --> Requested : sdlc_resume_task(task_id)
    Requested --> LoadSQLite
    LoadSQLite --> LoadCheckpoint
    LoadCheckpoint --> NotRecoverable : missing checkpoint
    LoadCheckpoint --> Failed : corrupt checkpoint
    LoadCheckpoint --> Mismatch : checkpoint/SQLite disagreement
    LoadCheckpoint --> Resumed : compatible latest checkpoint
    Mismatch --> Failed : no silent overwrite
    Resumed --> [*]
    NotRecoverable --> [*]
    Failed --> [*]
```

MVP recovery restores or confirms the latest accepted state. It does not perform
advanced replay, version-chain selection, git rollback, structural replanning,
or workspace snapshot restoration.

## Write Queue FSM

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Processing : write enqueued
    Processing --> Processing : more writes
    Processing --> Idle : queue empty
    Processing --> Draining : shutdown requested
    Draining --> Shutdown : queue drained
    Shutdown --> [*]
```

The write queue preserves accepted-state write ordering. It is not a distributed
queue and does not imply parallel workflow execution.

---


