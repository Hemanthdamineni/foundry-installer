"""Clean up runtime, cache, and temporary artifacts."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path
from typing import Sequence


def clean(
    dry_run: bool = False,
    include_env: bool = False,
    project_root: Path | None = None,
) -> int:
    """Clean up artifacts.

    Args:
        dry_run: If True, don't actually delete anything
        include_env: If True, also delete .venv and .pixi environments
        project_root: Root directory of the project (defaults to current working directory)

    Returns:
        Exit code (0 for success)
    """
    if project_root is None:
        project_root = Path.cwd()

    # Define what to clean
    artifacts = [
        # Runtime state
        (".runtime", "Runtime state and persistent data"),
        ("data", "Legacy runtime data (backward compatibility)"),
        # Caches
        (".cache", "Tool caches"),
        ("__pycache__", "Python bytecode cache"),
        (".ruff_cache", "Ruff linter cache"),
        (".mypy_cache", "Mypy type checker cache"),
        (".pytest_cache", "Pytest test cache"),
        ("node_modules", "Node.js dependencies"),
        (".opencode/node_modules", "OpenCode node dependencies"),
        # Build/test artifacts
        (".artifacts", "Build and test artifacts"),
        ("dist", "Distribution packages"),
        ("build", "Build directory"),
        ("*.egg-info", "Egg info directories"),
        (".eggs", "Eggs directory"),
        (".coverage", "Coverage data"),
        (".coverage.json", "Coverage JSON data"),
        ("htmlcov", "HTML coverage report"),
        ("graphify-out", "Graphify output"),
        # Logs
        ("*.log", "Log files"),
    ]

    if include_env:
        artifacts.extend([
            (".venv", "Python virtual environment"),
            (".pixi", "Pixi environment"),
            ("venv", "Legacy virtual environment"),
            ("env", "Legacy environment"),
        ])

    print("Cleaning artifacts...")
    print("-" * 60)

    deleted_count = 0
    skipped_count = 0

    for pattern, description in artifacts:
        paths = []
        if "*" in pattern:
            paths.extend(project_root.glob(pattern))
        else:
            path = project_root / pattern
            if path.exists():
                paths.append(path)

        for path in paths:
            try:
                if dry_run:
                    print(f"[DRY RUN] Would delete: {path} ({description})")
                    deleted_count += 1
                else:
                    if path.is_dir():
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                    print(f"Deleted: {path} ({description})")
                    deleted_count += 1
            except Exception as e:
                print(f"Skipped {path}: {e}")
                skipped_count += 1

    print("-" * 60)
    print(f"Cleanup complete: {deleted_count} items deleted, {skipped_count} skipped")
    return 0


def run_clean(argv: Sequence[str] | None = None) -> int:
    """Run the clean command from CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="sdlc clean",
        description="Clean up runtime, cache, and temporary artifacts"
    )
    parser.add_argument(
        "--dry-run", "-n",
        action="store_true",
        help="Show what would be deleted without actually deleting anything"
    )
    parser.add_argument(
        "--include-env",
        action="store_true",
        help="Also delete virtual environments (.venv, .pixi, etc.)"
    )

    args = parser.parse_args(argv)
    return clean(dry_run=args.dry_run, include_env=args.include_env)
