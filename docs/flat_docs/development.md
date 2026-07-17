# FILE: development/artifacts.md

# Artifact Management

This document describes the centralized artifact management system used in this project.

## Directory Structure

All generated artifacts are now organized into three main directories:

### `.runtime/`
- **Purpose**: Stores persistent runtime state and data
- **Contents**:
  - `sdlc.db`: SQLite database for tasks and execution state
  - `logs/`: Application log files
  - `traces/`: Execution traces in JSONL format
  - `checkpoints/`: Execution checkpoints for resuming tasks
  - `plugin_state/`: Plugin state data
  - `memory/`: Cross-task memory data
  - `index/`: Code index data
- **Safe to delete?**: Yes, but you will lose all task history and state

### `.cache/`
- **Purpose**: Stores tool caches for faster subsequent runs
- **Contents**:
  - Python bytecode (`__pycache__/`)
  - Ruff linter cache (`.ruff_cache/`)
  - Mypy type checker cache (`.mypy_cache/`)
  - Pytest test cache (`.pytest_cache/`)
  - Node.js dependencies (`node_modules/`)
- **Safe to delete?**: Yes, caches will be regenerated automatically

### `.artifacts/`
- **Purpose**: Stores build and test artifacts
- **Contents**:
  - Distribution packages (`dist/`)
  - Build directory (`build/`)
  - Coverage reports (`htmlcov/`, `.coverage`, `.coverage.json`)
  - Graphify output (`graphify-out/`)
  - Egg info directories (`*.egg-info/`, `.eggs/`)
- **Safe to delete?**: Yes

## Clean Command

The project provides a cross-platform `clean` command to manage artifacts.

### Usage

```bash
# Dry run (show what would be deleted)
python -m sdlc clean --dry-run
# or
python -m sdlc_mcp clean --dry-run

# Delete artifacts (keep environments)
python -m sdlc clean
# or
python -m sdlc_mcp clean

# Delete everything including environments
python -m sdlc clean --include-env
# or
python -m sdlc_mcp clean --include-env
```

### Options

- `--dry-run` / `-n`: Show what would be deleted without actually deleting
- `--include-env`: Also delete virtual environments (.venv, .pixi, etc.)

## Pre-Commit Protection

The project uses pre-commit hooks to prevent accidental staging of generated artifacts. The hooks check for:
- Files in `.runtime/`, `.cache/`, and `.artifacts/`
- Legacy `data/` directory files
- Cache directories like `__pycache__`, `.ruff_cache`, etc.

## Best Practices

1. **Always use the clean command** instead of manually deleting directories
2. **Use --dry-run first** to verify what will be deleted
3. **Avoid committing any generated artifacts** - they should always be in .gitignore
4. **Only use --include-env** if you really need to reset your development environment

## Backward Compatibility

The legacy `data/` directory is still supported and will be cleaned up by the clean command. All new code uses the `.runtime/` directory by default.

---


# FILE: development/contributing.md

# Contributing

Until MVP completion, contributions should protect the single operational
feature loop.

## Development Priorities

1. Keep `submit_output` authoritative.
2. Wire ToolExecutor and ToolGate into Coding/Testing.
3. Preserve SQLite as task authority.
4. Write latest checkpoints only after accepted transitions.
5. Implement explicit `sdlc_resume_task(task_id)` latest-checkpoint recovery.
6. Add integration tests before expanding scope.

## Do Not Add Before MVP

- extra workflows;
- distributed execution;
- multi-agent coordination;
- dashboards;
- vector memory;
- advanced replay;
- git rollback;
- coverage/security/benchmark gates as required gates;
- autonomous controller modes.

## Testing Expectations

Minimum useful checks:

```bash
pixi run pytest
pixi run ruff check sdlc tests
pixi run mypy sdlc
```

If Mypy is not installed or not configured in a local environment, the runtime
gate behavior still must be explicit unsupported/failed. Silent success is not
acceptable.

## Review Checklist

- Does the change affect the authoritative submit path?
- Does it mutate task state outside SQLite/write queue?
- Does it add a deferred system as a hidden dependency?
- Does it distinguish file existence from operational integration?
- Does it include failure-path validation?

---


# FILE: development/repository-structure.md

# Repository Structure

This guide describes the repository from an MVP implementation-readiness
perspective. It does not imply every present file is operational.

## MVP Runtime Areas

| Area | MVP role |
|---|---|
| `sdlc/server.py` / app entrypoint | exposes MCP/runtime tools |
| `sdlc/runtime/app.py` | initializes runtime context, store, queue, executor, gate |
| `sdlc/tools/phase.py` | authoritative `submit_output` path |
| `sdlc/storage/sqlite_store.py` | task state authority |
| `sdlc/runtime/write_queue.py` | ordered persistence writes |
| `sdlc/engine/checkpoint.py` | latest checkpoint write/load |
| `sdlc/adapters/tools/ruff.py` | lint gate adapter |
| `sdlc/adapters/tools/mypy.py` | type gate adapter |
| `sdlc/adapters/tools/pytest.py` | test gate adapter |
| `sdlc/runtime/tool_executor.py` | governed command execution |
| `sdlc/runtime/tool_gate.py` | deterministic gate evaluation |

## Deferred Or Scaffolded Areas

Files for enhanced checkpoints, rollback, replay, dashboards, team coordination,
advanced memory, context indexing, coverage, security, and benchmarks may exist.
They are not MVP runtime dependencies unless explicitly wired into
`submit_output` and covered by integration tests.

## Status Rule

Use runtime status language:

- `file exists`
- `scaffolded`
- `partially wired`
- `operationally integrated`
- `production-ready`
- `deferred`
- `non-operational concept`

Do not write "implemented" when the real meaning is "module exists."

---


# FILE: development/technical-debt-and-tradeoffs.md

# Technical Debt and Tradeoffs

> MVP-aligned technical debt inventory.

## P0 Debt Blocking MVP

| Debt | Impact | Fix |
|---|---|---|
| Submit pipeline is implicit | Validation/recovery cannot be inserted safely | Refactor `submit_output` into explicit stages |
| ToolExecutor not wired | Validation commands are not governed | Initialize in app lifespan and pass to phase tools |
| ToolGate not wired | Code phases can advance without tool truth | Enforce Coding/Testing gates before transition |
| Rejected attempts partially persisted | Recovery/status cannot explain failures | Persist rejected phase records and phase outputs |
| Latest checkpoint restore missing | Checkpoints do not provide recovery | Implement latest-checkpoint resume/recovery |
| Retry state not persisted | Retry behavior is not recoverable | Persist count and last failure reason |
| Non-feature modes accepted | False workflow support | Reject non-feature modes before MVP |

## P1 After MVP Loop Works

| Debt | Impact | Fix |
|---|---|---|
| Judge fail-open policy implicit | Model failure can pass silently | Make policy explicit and testable |
| Adapter healthcheck policy unclear | Missing tools may appear as passing | Report healthy/unhealthy required adapters |
| Stage-level tracing partial | Harder debugging | Add spans after pipeline is stable |

## Deferred Debt

These are real but post-MVP:

- enhanced checkpoint chains;
- git rollback;
- deterministic replay;
- memory/context injection;
- dashboards;
- extra workflows;
- sandbox hardening;
- enterprise integrations.

## Accepted MVP Tradeoffs

- Workspace-root validation is acceptable before changed-file targeting.
- Latest checkpoint restore is enough before versioned checkpoint chains.
- Simple bounded retry is enough before five-level recovery.
- Feature-only workflow is required before workflow families.

---


