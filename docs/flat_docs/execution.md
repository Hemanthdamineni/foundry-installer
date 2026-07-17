# FILE: execution/execution-and-validation.md

# Execution and Validation

> MVP execution and validation contract.

## MCP Runtime

Foundry exposes the runtime through FastMCP tools. The MVP tools that matter for
the execution loop are:

- `sdlc_create_task`
- `sdlc_get_next_action`
- `sdlc_submit_output`
- `sdlc_get_status`
- `sdlc_cancel_task`

Other tools may exist but are not MVP validation authority.

## Submit Output Flow

`sdlc_submit_output` is where runtime authority converges:

```
load task
  -> phase/status guard
  -> budget/retry guard
  -> FSM target resolution
  -> schema validation
  -> optional judge
  -> ToolExecutor for Coding/Testing
  -> ToolGate for Coding/Testing
  -> accepted/rejected persistence
  -> checkpoint on accepted transition
```

## ToolExecutor Payload

MVP validation adapters receive a dict payload:

```python
{
    "task_id": task_id,
    "phase": phase,
    "path": workspace_path,
    "timeout_s": 30,
}
```

`path` is the workspace root for MVP. Changed-file targeting is post-MVP unless
already available without changing runtime boundaries.

## ToolGate Policy

MVP gate order:

```
Coding:  lint -> types -> tests
Testing: lint -> types -> tests
```

Tool mapping:

| Gate | Tool |
|---|---|
| lint | ruff |
| types | mypy |
| tests | pytest |

Mypy policy for MVP: required if registered and healthy; if unavailable in local
test/dev environments, the runtime must return an explicit unsupported/failed
gate result. Silent pass is not allowed.

## Result Mapping

ToolExecutor `ToolResult` maps to ToolGate `GateResult`:

| ToolResult | GateResult |
|---|---|
| `tool` | `tool` |
| configured gate name | `gate` |
| `passed` | `passed` |
| `output` | `output` |
| `errors` | `errors` |
| `duration_ms` | `duration_ms` |

The ToolGate decision, not ToolExecutor alone, controls code-phase acceptance.

---


# FILE: execution/model-routing-and-providers.md

# Model Routing and Providers

Model routing is secondary to deterministic runtime wiring.

## MVP Requirement

MVP may use the existing provider/router path for optional judge behavior, but
the submit pipeline must remain deterministic around it:

- schema validation runs before judge;
- judge failure policy is explicit;
- judge/model transient failures are bounded if retried;
- judge rejection does not advance phase;
- ToolGate remains authoritative for Coding/Testing.

## Deferred

Advanced model selection, confidence analytics, fallback trees, provider
optimization, cost-aware routing, and workflow-specific routing are post-MVP.

Provider modules may exist, but model routing is not the measure of MVP
readiness. Runtime integration is.

---


# FILE: execution/repository-and-context-indexing.md

# Repository and Context Indexing

Repository indexing is not part of the MVP critical path.

## MVP Position

The first operational loop does not require semantic context retrieval,
dependency expansion, tree-sitter indexing, graph visualization, vector search,
or context harvesting.

The submit path may use the workspace root for validation:

```python
{"path": workspace_path}
```

Changed-file targeting and structural context selection are post-MVP
optimizations.

## Deferred

Index pipelines, dependency graph engines, symbol extraction, tree-sitter,
graphify, embedding/vector retrieval, context harvesters, and impact analysis
must not block ToolExecutor, ToolGate, checkpoint, persistence, or recovery work.

---


