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
