"""Tests for ToolExecutor — timeout, retry, normalization, file change detection."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from sdlc.adapters.execution.sandbox import SandboxAdapter
from sdlc.config import SandboxConfig
from sdlc.runtime import secret_scanner
from sdlc.runtime.tool_executor import ToolExecutor, ToolResult, is_binary_content, is_binary_file
from sdlc.runtime.tool_gate import GateResult, GateSequenceResult, ToolGate
from sdlc.runtime.tools.phase import (
    _affected_test_files,
    _execute_gates,
    _execute_gates_on_changed,
    _gate_targets,
    _is_pytest_exit_code_5,
    _run_secret_scanner_gate,
)


class TestFileChangeDetection:
    """Tests for ToolExecutor.detect_changed_files."""

    def test_no_files_no_changes(self) -> None:
        """Empty directory returns no changes."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            result = executor.detect_changed_files(td)
            assert result == []

    def test_new_file_detected(self) -> None:
        """A new file is detected as changed on first scan."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "main.py").write_text("x = 1\n")
            changed = executor.detect_changed_files(str(root))
            assert changed == ["main.py"]

    def test_no_changes_on_second_scan(self) -> None:
        """Files unchanged between scans produce no changes."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "main.py").write_text("x = 1\n")
            executor.detect_changed_files(str(root))
            changed = executor.detect_changed_files(str(root))
            assert changed == []

    def test_modified_file_detected(self) -> None:
        """A modified file is detected as changed."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f = root / "main.py"
            f.write_text("x = 1\n")
            executor.detect_changed_files(str(root))

            f.write_text("x = 2\n")
            changed = executor.detect_changed_files(str(root))
            assert changed == ["main.py"]

    def test_multiple_files(self) -> None:
        """Multiple new files all appear in changed list."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("a\n")
            (root / "b.py").write_text("b\n")
            changed = executor.detect_changed_files(str(root))
            assert sorted(changed) == ["a.py", "b.py"]

    def test_partial_modification(self) -> None:
        """Only modified files appear in changed list on second scan."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.py").write_text("a\n")
            (root / "b.py").write_text("b\n")
            executor.detect_changed_files(str(root))

            (root / "a.py").write_text("a_modified\n")
            changed = executor.detect_changed_files(str(root))
            assert changed == ["a.py"]

    def test_non_py_files_excluded_by_default(self) -> None:
        """Default pattern only matches .py files."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "main.py").write_text("x = 1\n")
            (root / "data.json").write_text('{"k": "v"}\n')
            changed = executor.detect_changed_files(str(root))
            assert changed == ["main.py"]

    def test_custom_pattern(self) -> None:
        """Custom pattern filters files accordingly."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "main.py").write_text("x = 1\n")
            (root / "data.json").write_text('{"k": "v"}\n')
            changed = executor.detect_changed_files(str(root), pattern="*.json")
            assert changed == ["data.json"]

    def test_invalid_path_returns_empty(self) -> None:
        """Non-existent path returns empty list without error."""
        executor = ToolExecutor()
        result = executor.detect_changed_files("/nonexistent/path")
        assert result == []

    def test_subdirectory_files_included(self) -> None:
        """Files in subdirectories are detected with relative paths."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src/app.py").write_text("def f(): pass\n")
            changed = executor.detect_changed_files(str(root))
            assert changed == ["src/app.py"]

    def test_deleted_file_no_longer_reported(self) -> None:
        """After a file is deleted, it is not reported as changed on next scan."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            f = root / "main.py"
            f.write_text("x = 1\n")
            executor.detect_changed_files(str(root))

            f.unlink()
            changed = executor.detect_changed_files(str(root))
            # Deleted files are no longer in the glob, so not reported
            assert changed == []

    def test_cache_is_per_workspace(self) -> None:
        """File hash cache is isolated per workspace path."""
        executor = ToolExecutor()
        with (
            tempfile.TemporaryDirectory() as td1,
            tempfile.TemporaryDirectory() as td2,
        ):
            root1 = Path(td1)
            root2 = Path(td2)
            (root1 / "a.py").write_text("same content\n")
            (root2 / "b.py").write_text("same content\n")

            executor.detect_changed_files(str(root1))
            executor.detect_changed_files(str(root2))

            # Each workspace should have its own cache
            assert set(executor._file_hash_cache.keys()) == {str(root1), str(root2)}

            # Second scan of workspace1 should show no changes
            changed = executor.detect_changed_files(str(root1))
            assert changed == []

    def test_payload_includes_changed_files(self) -> None:
        """Verify the payload structure that _execute_gates builds includes changed_files."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "test_me.py").write_text("def test_pass(): pass\n")

            changed = executor.detect_changed_files(str(root))

            payload: dict[str, object] = {
                "task_id": "test-task",
                "phase": "Testing",
                "path": str(root),
                "timeout_s": 30,
                "changed_files": changed,
            }

            assert "changed_files" in payload
            assert payload["changed_files"] == ["test_me.py"]


class TestGateTargets:
    """Tests for _gate_targets used in per-file gate execution."""

    def test_ruff_gets_all_py_files(self) -> None:
        """ruff target includes all .py files."""
        files = ["src/main.py", "src/utils.py", "data.json", "readme.md"]
        result = _gate_targets("ruff", files)
        assert result == ["src/main.py", "src/utils.py"]

    def test_mypy_gets_all_py_files(self) -> None:
        """mypy target includes all .py files."""
        files = ["src/main.py", "src/utils.py", "tests/test_main.py"]
        result = _gate_targets("mypy", files)
        assert result == ["src/main.py", "src/utils.py", "tests/test_main.py"]

    def test_pytest_only_test_files(self) -> None:
        """pytest target only includes test-related .py files."""
        files = [
            "src/main.py",
            "src/utils.py",
            "tests/test_main.py",
            "tests/test_utils.py",
            "conftest.py",
            "setup.py",
        ]
        result = _gate_targets("pytest", files)
        assert result == ["tests/test_main.py", "tests/test_utils.py"]

    def test_pytest_test_prefix(self) -> None:
        """Files starting with test_ are included for pytest."""
        files = ["test_foo.py", "test_bar.py", "main.py"]
        result = _gate_targets("pytest", files)
        assert result == ["test_foo.py", "test_bar.py"]

    def test_pytest_suffix_test(self) -> None:
        """Files ending with _test.py are included for pytest."""
        files = ["foo_test.py", "bar_test.py", "main.py"]
        result = _gate_targets("pytest", files)
        assert result == ["foo_test.py", "bar_test.py"]

    def test_empty_files_returns_empty(self) -> None:
        """Empty changed file list returns empty target list."""
        result = _gate_targets("ruff", [])
        assert result == []
        result = _gate_targets("pytest", [])
        assert result == []

    def test_no_relevant_files_for_pytest(self) -> None:
        """No test files in changed list returns empty for pytest."""
        result = _gate_targets("pytest", ["src/main.py", "src/utils.py"])
        assert result == []


class TestIsPytestExitCode5:
    """Tests for _is_pytest_exit_code_5 helper."""

    def test_exit_code_5_pytest(self) -> None:
        """Exit code 5 with pytest tool returns True."""
        result = ToolResult(tool="pytest", passed=False, returncode=5)
        assert _is_pytest_exit_code_5(result) is True

    def test_exit_code_0_pytest(self) -> None:
        """Exit code 0 with pytest tool returns False."""
        result = ToolResult(tool="pytest", passed=True, returncode=0)
        assert _is_pytest_exit_code_5(result) is False

    def test_exit_code_5_ruff(self) -> None:
        """Exit code 5 with non-pytest tool returns False."""
        result = ToolResult(tool="ruff", passed=False, returncode=5)
        assert _is_pytest_exit_code_5(result) is False

    def test_exit_code_1_pytest(self) -> None:
        """Exit code 1 (test failures) with pytest returns False."""
        result = ToolResult(tool="pytest", passed=False, returncode=1)
        assert _is_pytest_exit_code_5(result) is False


class TestExecuteGatesOnChanged:
    """Tests for per-file gate execution on changed files."""

    @pytest.mark.asyncio
    async def test_empty_targets_passes_trivially(self) -> None:
        """Gate passes when no targets are relevant."""
        executor = MagicMock(spec=ToolExecutor)
        gate = ToolGate()
        gates = [("lint", "ruff"), ("tests", "pytest")]
        changed = ["src/main.py"]  # no test files for pytest

        result = await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/ws",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/ws", "timeout_s": 30},
        )

        assert result.passed is True
        # ruff gate ran, pytest gate passed trivially (no test files changed)
        assert len(result.gates) == 2

    @pytest.mark.asyncio
    async def test_all_files_pass(self) -> None:
        """Gate sequence passes when all per-file checks pass."""
        executor = MagicMock(spec=ToolExecutor)
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]
        changed = ["src/main.py"]

        result = await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/ws",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/ws", "timeout_s": 30},
        )

        assert result.passed is True
        executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_fail_fast_on_file_failure(self) -> None:
        """Gate fails on first file that fails, remaining gates are skipped."""
        executor = MagicMock(spec=ToolExecutor)
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=False, returncode=1, errors="lint error",
        ))
        gate = ToolGate()
        gates = [("lint", "ruff"), ("types", "mypy")]
        changed = ["src/main.py", "src/utils.py"]

        result = await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/ws",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/ws", "timeout_s": 30},
        )

        assert result.passed is False
        assert result.failed_at == "lint"
        # Second gate should be skipped
        assert result.gates[1].skipped is True

    @pytest.mark.asyncio
    async def test_pytest_no_tests_collected_skipped(self) -> None:
        """pytest exit code 5 (no tests collected) does not fail the gate."""
        executor = MagicMock(spec=ToolExecutor)
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="pytest", passed=False, returncode=5,
        ))
        gate = ToolGate()
        gates = [("tests", "pytest")]
        changed = ["tests/test_main.py"]

        result = await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/ws",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/ws", "timeout_s": 30},
        )

        # Exit code 5 is "no tests collected" — should be treated as pass
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_pytest_real_failure(self) -> None:
        """pytest exit code 1 (test failure) correctly fails the gate."""
        executor = MagicMock(spec=ToolExecutor)
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="pytest", passed=False, returncode=1, errors="test assertion error",
        ))
        gate = ToolGate()
        gates = [("tests", "pytest")]
        changed = ["tests/test_main.py"]

        result = await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/ws",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/ws", "timeout_s": 30},
        )

        assert result.passed is False

    @pytest.mark.asyncio
    async def test_excludes_test_files_via_path(self) -> None:
        """Verify that per-file paths are correctly constructed."""
        executor = MagicMock(spec=ToolExecutor)
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]
        changed = ["src/main.py", "src/utils.py"]

        await _execute_gates_on_changed(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            changed, {"task_id": "t-1", "phase": "Coding", "path": "/workspace", "timeout_s": 30},
        )

        # Each changed file should be called with its full path
        calls = executor.execute.call_args_list
        assert len(calls) == 2
        # First call: first file
        assert calls[0].args[0] == "ruff"
        assert calls[0].args[1]["path"] == "/workspace/src/main.py"
        # Second call: second file
        assert calls[1].args[0] == "ruff"
        assert calls[1].args[1]["path"] == "/workspace/src/utils.py"


class TestAffectedTestFiles:
    """Tests for _affected_test_files — mapping source files to test files."""

    def test_source_file_maps_to_test_file(self) -> None:
        """Changed source file finds its corresponding test file."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "sdlc").mkdir()
            (root / "sdlc/tests").mkdir(parents=True)
            (root / "sdlc/runtime").mkdir(parents=True)
            # Create source file
            (root / "sdlc/runtime/tool_executor.py").write_text("x = 1\n")
            # Create corresponding test file
            (root / "sdlc/tests/test_tool_executor.py").write_text("def test_x(): pass\n")

            result = _affected_test_files(
                ["sdlc/runtime/tool_executor.py"], str(root),
            )
            assert "sdlc/tests/test_tool_executor.py" in result

    def test_source_file_with_no_test_returns_empty(self) -> None:
        """Changed source file with no corresponding test returns empty list."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            (root / "src/main.py").write_text("x = 1\n")

            result = _affected_test_files(["src/main.py"], str(root))
            assert result == []

    def test_changed_test_file_includes_itself(self) -> None:
        """A changed test file includes itself in the result."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "tests/test_foo.py").write_text("def test_foo(): pass\n")

            result = _affected_test_files(["tests/test_foo.py"], str(root))
            assert "tests/test_foo.py" in result

    def test_empty_changed_files_returns_empty(self) -> None:
        """Empty changed files list returns empty."""
        result = _affected_test_files([], "/tmp")
        assert result == []

    def test_multiple_source_files_map_to_tests(self) -> None:
        """Multiple changed source files map to their respective test files."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "sdlc/runtime").mkdir(parents=True)
            (root / "sdlc/runtime/executor.py").write_text("x = 1\n")
            (root / "sdlc/runtime/gate.py").write_text("y = 2\n")
            (root / "tests/test_executor.py").write_text("def test_x(): pass\n")
            (root / "tests/test_gate.py").write_text("def test_y(): pass\n")

            result = _affected_test_files(
                ["sdlc/runtime/executor.py", "sdlc/runtime/gate.py"], str(root),
            )
            assert "tests/test_executor.py" in result
            assert "tests/test_gate.py" in result

    def test_invalid_workspace_returns_empty(self) -> None:
        """Non-existent workspace path returns empty list."""
        result = _affected_test_files(["src/main.py"], "/nonexistent/path")
        assert result == []

    def test_non_py_files_ignored(self) -> None:
        """Non-Python files are ignored by the mapper."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data.json").write_text('{"k": "v"}\n')

            result = _affected_test_files(["data.json"], str(root))
            assert result == []

    def test_test_file_prefix_pattern_included(self) -> None:
        """Files starting with test_ are included even without tests dir."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "test_util.py").write_text("def test_util(): pass\n")

            result = _affected_test_files(["test_util.py"], str(root))
            # test_util.py is itself a test file
            assert "test_util.py" in result

    def test_test_suffix_pattern_included(self) -> None:
        """Files ending with _test.py are included."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "util_test.py").write_text("def test_util(): pass\n")

            result = _affected_test_files(["util_test.py"], str(root))
            assert "util_test.py" in result

    def test_no_duplicates(self) -> None:
        """Result should not contain duplicate paths."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "src").mkdir()
            (root / "src/tool_executor.py").write_text("x = 1\n")
            (root / "tests/test_tool_executor.py").write_text("def test_x(): pass\n")

            # Pass both the source and the test file as changed
            result = _affected_test_files(
                ["src/tool_executor.py", "tests/test_tool_executor.py"],
                str(root),
            )
            # Should appear only once
            assert result.count("tests/test_tool_executor.py") == 1


class TestAllFilesFlag:
    """Tests for the --all-files flag that overrides changed-file targeting."""

    @pytest.mark.asyncio
    async def test_all_files_skips_per_file_targeting_coding(self) -> None:
        """all_files=True in Coding phase skips per-file targeting."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=["src/main.py"])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]

        result = await _execute_gates(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            all_files=True,
        )

        # Should have passed — the gate ran on the full workspace
        assert result.passed is True
        # Should NOT have called _execute_gates_on_changed (i.e. execute was called
        # once for the full workspace, not per-file)
        executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_files_skips_per_file_targeting_testing(self) -> None:
        """all_files=True in Testing phase skips per-file targeting."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=["src/main.py"])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="pytest", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("tests", "pytest")]

        result = await _execute_gates(
            executor, gate, gates, "t-1", "Testing", "/workspace",
            all_files=True,
        )

        # Should have passed — the gate ran on the full workspace
        assert result.passed is True
        executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_files_still_detects_changed_files(self) -> None:
        """all_files=True still detects changed files for payload but does not use them for targeting."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=["src/main.py"])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]

        await _execute_gates(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            all_files=True,
        )

        # detect_changed_files should still have been called
        executor.detect_changed_files.assert_called_once_with("/workspace")

    @pytest.mark.asyncio
    async def test_default_all_files_still_uses_per_file(self) -> None:
        """all_files=False (default) still uses per-file targeting for Coding phase."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=["src/main.py"])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]

        await _execute_gates(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            all_files=False,
        )

        # Should have called execute for each changed file (per-file targeting)
        # After _execute_gates_on_changed is called, each changed file
        # becomes a separate execute call -> 1 call for 1 file
        executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_files_with_no_changed_files(self) -> None:
        """all_files=True with no changed files still runs full workspace."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=[])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]

        result = await _execute_gates(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            all_files=True,
        )

        assert result.passed is True
        executor.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_all_files_uses_workspace_path_in_payload(self) -> None:
        """all_files=True uses workspace path (not per-file path) in the execution payload."""
        executor = MagicMock(spec=ToolExecutor)
        executor.detect_changed_files = MagicMock(return_value=["src/main.py"])
        executor.execute = AsyncMock(return_value=ToolResult(
            tool="ruff", passed=True, returncode=0,
        ))
        gate = ToolGate()
        gates = [("lint", "ruff")]

        await _execute_gates(
            executor, gate, gates, "t-1", "Coding", "/workspace",
            all_files=True,
        )

        # Payload should use the workspace path, not a per-file path
        call_args = executor.execute.call_args
        assert call_args is not None
        assert call_args[0][0] == "ruff"  # tool name
        payload = call_args[0][1]
        assert payload["path"] == "/workspace"  # full workspace path
        assert "changed_files" in payload  # still has changed_files


class TestSandboxPathRestrictions:
    """Tests for ToolExecutor sandbox path restrictions."""

    @pytest.mark.asyncio
    async def test_restricted_path_raises_permanent_failure(self) -> None:
        """Executing on a path under a restricted path returns permanent failure."""
        executor = ToolExecutor(restricted_paths=["/etc"])
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())
        result = await executor.execute("test_sandbox", {"path": "/etc/passwd"})
        assert isinstance(result, ToolResult)
        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "restricted" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_allowed_path_passes_through(self) -> None:
        """Executing on a path not under any restricted path proceeds normally."""
        executor = ToolExecutor(restricted_paths=["/etc", "/usr"])
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_allow"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())
        result = await executor.execute("test_sandbox_allow", {"path": "/home/user/project"})
        assert isinstance(result, ToolResult)
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_no_restricted_paths_allows_all(self) -> None:
        """With no restricted paths configured, all paths are allowed."""
        executor = ToolExecutor()
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_all"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())
        result = await executor.execute("test_sandbox_all", {"path": "/etc/passwd"})
        assert isinstance(result, ToolResult)
        assert result.passed is True

    def test_exact_restricted_path_match(self) -> None:
        """Executing exactly on a restricted path is rejected."""
        executor = ToolExecutor(restricted_paths=["/etc"])
        try:
            executor._check_sandbox_path("/etc")
            assert False, "Expected PermissionError"
        except PermissionError:
            pass

    def test_set_restricted_paths_updates_restrictions(self) -> None:
        """set_restricted_paths updates the restricted paths after init."""
        executor = ToolExecutor()
        assert executor._restricted_paths == []
        executor.set_restricted_paths(["/etc"])
        assert executor._restricted_paths == ["/etc"]
        try:
            executor._check_sandbox_path("/etc/passwd")
            assert False, "Expected PermissionError"
        except PermissionError:
            pass

    def test_path_not_in_restricted_is_allowed(self) -> None:
        """_check_sandbox_path does not raise for allowed paths."""
        executor = ToolExecutor(restricted_paths=["/etc", "/usr"])
        # Should not raise
        executor._check_sandbox_path("/home/user")
        executor._check_sandbox_path("/tmp")
        executor._check_sandbox_path("/var")


class TestSandboxConfigLoading:
    """Tests for ToolExecutor.load_sandbox_config — YAML-based sandbox config loading."""

    def test_load_sandbox_config_applies_all_fields(self) -> None:
        """load_sandbox_config reads YAML and applies all sandbox fields."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: true\n"
                "denied_paths:\n"
                "  - /etc\n"
                "  - /sys\n"
                "readonly_paths:\n"
                "  - /usr\n"
                "writable_paths:\n"
                "  - /workspace\n",
            )
            executor.load_sandbox_config(str(config_path))

        assert executor._sandbox_enabled is True
        assert executor._denied_paths == ["/etc", "/sys"]
        assert executor._readonly_paths == ["/usr"]
        assert executor._writable_paths == ["/workspace"]
        # _restricted_paths should combine denied + readonly
        assert "/etc" in executor._restricted_paths
        assert "/sys" in executor._restricted_paths
        assert "/usr" in executor._restricted_paths

    def test_load_sandbox_config_enables_path_restrictions(self) -> None:
        """After loading config, restricted paths are enforced."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: true\n"
                "denied_paths:\n"
                "  - /etc\n"
                "readonly_paths: []\n"
                "writable_paths:\n"
                "  - /tmp\n",
            )
            executor.load_sandbox_config(str(config_path))

        # Restricted path /etc should be rejected
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_loaded"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        import asyncio
        executor.register(FakeAdapter())

        # This should be blocked
        result = asyncio.run(executor.execute("test_sandbox_loaded", {"path": "/etc/passwd"}))
        assert result.passed is False
        assert result.failure_class == "permanent"

        # This should pass (under writable /tmp)
        result = asyncio.run(executor.execute("test_sandbox_loaded", {"path": "/tmp/foo.py"}))
        assert result.passed is True

    def test_load_sandbox_config_empty_yaml_defaults(self) -> None:
        """Empty YAML file results in sandbox disabled with empty path lists."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text("")
            executor.load_sandbox_config(str(config_path))

        assert executor._sandbox_enabled is False
        assert executor._denied_paths == []
        assert executor._readonly_paths == []
        assert executor._writable_paths == []

    def test_load_sandbox_config_missing_file_raises(self) -> None:
        """load_sandbox_config raises FileNotFoundError for missing file."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "nonexistent.yaml"
            try:
                executor.load_sandbox_config(str(config_path))
                assert False, "Expected FileNotFoundError"
            except FileNotFoundError:
                pass

    def test_load_sandbox_config_partial_fields(self) -> None:
        """Partial YAML only overrides fields that are present."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: true\n"
                "denied_paths:\n"
                "  - /etc\n",
            )
            executor.load_sandbox_config(str(config_path))

        assert executor._sandbox_enabled is True
        assert executor._denied_paths == ["/etc"]
        # Other fields default to empty
        assert executor._readonly_paths == []
        assert executor._writable_paths == []

    def test_load_sandbox_config_overrides_previous_config(self) -> None:
        """Calling load_sandbox_config replaces any prior sandbox configuration."""
        executor = ToolExecutor()
        executor.configure_sandbox(enabled=True, denied_paths=["/old"], readonly_paths=[], writable_paths=["/tmp"])

        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: false\n"
                "denied_paths:\n"
                "  - /new\n"
                "readonly_paths: []\n"
                "writable_paths:\n"
                "  - /workspace\n",
            )
            executor.load_sandbox_config(str(config_path))

        # Should have been overridden
        assert executor._sandbox_enabled is False
        assert executor._denied_paths == ["/new"]
        assert executor._writable_paths == ["/workspace"]


class TestSecretScannerScan:
    """Tests for secret_scanner.scan_text — pattern detection."""

    def test_aws_key_detected(self) -> None:
        """AWS Access Key ID is detected."""
        findings = secret_scanner.scan_text("aws_access_key = 'AKIAIOSFODNN7EXAMPLE'")
        types = [f["type"] for f in findings]
        assert "AWS Access Key ID" in types

    def test_github_token_detected(self) -> None:
        """GitHub token pattern is detected."""
        findings = secret_scanner.scan_text("token = 'ghp_abcdefghijklmnopqrstuvwxyzABCD012345'")
        types = [f["type"] for f in findings]
        assert "GitHub Token" in types

    def test_private_key_detected(self) -> None:
        """Private key header is detected."""
        findings = secret_scanner.scan_text("-----BEGIN RSA PRIVATE KEY-----")
        types = [f["type"] for f in findings]
        assert "Private Key" in types

    def test_jwt_detected(self) -> None:
        """JWT token pattern is detected."""
        findings = secret_scanner.scan_text(
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        )
        types = [f["type"] for f in findings]
        assert "JWT Token" in types

    def test_db_connection_string_detected(self) -> None:
        """Database connection string with credentials is detected."""
        findings = secret_scanner.scan_text("mongodb://admin:secret123@localhost:27017/mydb")
        types = [f["type"] for f in findings]
        assert "Database Connection String (with credentials)" in types

    def test_slack_token_detected(self) -> None:
        """Slack token pattern is detected."""
        findings = secret_scanner.scan_text("slack_token = 'xoxb-123456789012-123456789012-abc123def456'")
        types = [f["type"] for f in findings]
        assert "Slack Token" in types

    def test_generic_api_key_detected(self) -> None:
        """Generic API key assignment is detected."""
        findings = secret_scanner.scan_text('api_key = "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6"')
        types = [f["type"] for f in findings]
        assert "Generic API Key" in types

    def test_clean_code_no_findings(self) -> None:
        """Code with no secrets returns no findings."""
        code = """
def hello():
    name = "world"
    return f"Hello, {name}!"
"""
        findings = secret_scanner.scan_text(code)
        assert findings == []

    def test_gitlab_token_detected(self) -> None:
        """GitLab personal access token is detected."""
        findings = secret_scanner.scan_text("token = 'glpat-ABCDEFGHIJ1234567890'")
        types = [f["type"] for f in findings]
        assert "GitLab Personal Access Token" in types

    def test_heroku_api_key_detected(self) -> None:
        """Heroku API key is detected."""
        findings = secret_scanner.scan_text('heroku_api_key = "abcdefghijklmnopqrstuvwxyz0123456789ABCD"')
        types = [f["type"] for f in findings]
        assert "Heroku API Key" in types

    def test_discord_token_detected(self) -> None:
        """Discord bot token is detected."""
        findings = secret_scanner.scan_text(
            "discord_token = 'FAKE_TOKEN_FOR_TESTING_0123456789abcdefghijklmnop'",
        )
        types = [f["type"] for f in findings]
        assert "Discord Token" in types

    def test_telegram_bot_token_detected(self) -> None:
        """Telegram bot token is detected."""
        findings = secret_scanner.scan_text('telegram_bot_token = "1234567890:ABCdefGHIjklMNOpqRStuvWXYZ0123456789-ab"')
        types = [f["type"] for f in findings]
        assert "Telegram Bot Token" in types

    def test_finding_has_correct_keys(self) -> None:
        """Each finding has line, type, match, and severity keys."""
        findings = secret_scanner.scan_text("key = 'AKIAIOSFODNN7EXAMPLE'")
        assert len(findings) >= 1
        f = findings[0]
        assert "line" in f
        assert "type" in f
        assert "match" in f
        assert "severity" in f
        assert f["line"] == 1


class TestSecretScannerFile:
    """Tests for secret_scanner.scan_file."""

    def test_scan_py_file_with_secret(self) -> None:
        """scan_file detects secrets in a .py file."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "config.py"
            fpath.write_text('API_KEY = "sk-abcdefghijklmnopqrstuvwxyz1234567890"\n')
            findings = secret_scanner.scan_file(str(fpath))
            assert len(findings) >= 1
            # First finding should have the file key
            assert findings[0].get("file") == str(fpath)

    def test_scan_binary_file_returns_empty(self) -> None:
        """Binary/unreadable files return empty findings."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "data.bin"
            fpath.write_bytes(b"\x00\x01\x02\x03\x90\xff")
            findings = secret_scanner.scan_file(str(fpath))
            assert findings == []

    def test_missing_file_returns_empty(self) -> None:
        """Non-existent file returns empty findings."""
        findings = secret_scanner.scan_file("/nonexistent/path/file.py")
        assert findings == []

    def test_scan_ignored_path_returns_empty(self) -> None:
        """Files matching ignore patterns are skipped."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "secret.png"
            fpath.write_text("should not be scanned")
            findings = secret_scanner.scan_file(str(fpath))
            assert findings == []


class TestSecretScannerEnabled:
    """Tests for secret_scanner.is_enabled."""

    def test_disabled_by_default(self) -> None:
        """is_enabled returns False when env var is not set."""
        assert secret_scanner.is_enabled() is False

    def test_enabled_with_1(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is '1'."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "1")
        assert secret_scanner.is_enabled() is True

    def test_enabled_with_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'true'."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "true")
        assert secret_scanner.is_enabled() is True

    def test_enabled_with_yes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'yes'."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "yes")
        assert secret_scanner.is_enabled() is True

    def test_disabled_with_0(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is '0'."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "0")
        assert secret_scanner.is_enabled() is False

    def test_disabled_with_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is 'off'."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "off")
        assert secret_scanner.is_enabled() is False


class TestSecretScannerGateTargets:
    """Tests that secret_scanner returns all files from _gate_targets."""

    def test_secret_scanner_gets_all_files(self) -> None:
        """secret_scanner target includes all file types, not just .py."""
        files = ["src/main.py", "src/config.json", ".env", "data.yaml", "readme.md"]
        result = _gate_targets("secret_scanner", files)
        assert result == files

    def test_secret_scanner_empty_files(self) -> None:
        """Empty list returns empty list."""
        result = _gate_targets("secret_scanner", [])
        assert result == []


class TestSecretScannerGate:
    """Tests for _run_secret_scanner_gate integration."""

    @pytest.mark.asyncio
    async def test_disabled_by_default_returns_skipped(self) -> None:
        """Gate is skipped when env var is not set."""
        result = await _run_secret_scanner_gate(
            "secrets",
            {"path": "/tmp", "changed_files": []},
            "/tmp",
        )
        assert result.skipped is True
        assert result.passed is True
        assert "disabled" in result.skip_reason.lower()

    @pytest.mark.asyncio
    async def test_no_secrets_in_clean_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gate passes when no secrets found in scanned file."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "1")
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "clean.py"
            fpath.write_text("x = 1\n")
            result = await _run_secret_scanner_gate(
                "secrets",
                {"path": str(fpath), "changed_files": ["clean.py"]},
                td,
            )
            assert result.passed is True
            assert result.skipped is False
            assert "No secrets detected" in result.output

    @pytest.mark.asyncio
    async def test_detects_secrets_in_file(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gate fails when secrets are found in scanned file."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "1")
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "bad.py"
            fpath.write_text('aws_key = "AKIAIOSFODNN7EXAMPLE"\n')
            result = await _run_secret_scanner_gate(
                "secrets",
                {"path": str(fpath), "changed_files": ["bad.py"]},
                td,
            )
            assert result.passed is False
            assert result.skipped is False
            assert "secret" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_scans_changed_files_in_directory(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gate scans changed_files list when path is a directory."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "1")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "src").mkdir()
            bad = root / "src" / "config.py"
            bad.write_text('API_SECRET = "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6q7r8s9t0"\n')
            (root / "src" / "utils.py").write_text("def util(): pass\n")

            result = await _run_secret_scanner_gate(
                "secrets",
                {"path": td, "changed_files": ["src/config.py", "src/utils.py"]},
                td,
            )
            assert result.passed is False
            assert result.skipped is False
            assert "secret" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_secret_in_env_file_detected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Non-.py files like .env are also scanned."""
        monkeypatch.setenv("SDLC_SECRET_SCANNER_ENABLED", "1")
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text("GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyzABCD012345\n")
            result = await _run_secret_scanner_gate(
                "secrets",
                {"path": str(env_file), "changed_files": [".env"]},
                td,
            )
            assert result.passed is False
            assert "GitHub" in result.output


class TestSecretScannerGateOrder:
    """Tests that the secrets gate is included in the default gate order."""

    def test_secrets_in_default_gate_order(self) -> None:
        """The default gate order includes the secrets gate."""
        gate = ToolGate()
        gates = gate.get_gates_for_phase("Coding")
        gate_names = [g[0] for g in gates]
        assert "secrets" in gate_names

    def test_secrets_gate_can_be_excepted(self) -> None:
        """The secrets gate can be skipped via add_exception."""
        gate = ToolGate()
        gate.add_exception("Coding", "secrets")
        gates = gate.get_gates_for_phase("Coding")
        gate_names = [g[0] for g in gates]
        assert "secrets" not in gate_names


class TestPathTraversalProtection:
    """Tests for ToolExecutor path traversal protection."""

    def test_traversal_outside_workspace_rejected(self) -> None:
        """Path with .. escaping workspace root is rejected."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            traversal_path = str(root / "subdir" / ".." / ".." / "etc" / "passwd")
            try:
                executor._validate_path_no_traversal(traversal_path)
                assert False, "Expected PermissionError"
            except PermissionError as e:
                assert "traversal" in str(e).lower()

    def test_valid_path_within_workspace_accepted(self) -> None:
        """Path within workspace root is accepted and resolved."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            (root / "src").mkdir()
            (root / "src" / "main.py").write_text("x = 1\n")
            safe = executor._validate_path_no_traversal(str(root / "src" / "main.py"))
            # Path should resolve to canonical form
            assert Path(safe).resolve() == (root / "src" / "main.py").resolve()

    def test_no_workspace_root_allows_any_path(self) -> None:
        """When workspace_root is None, no traversal check is applied."""
        executor = ToolExecutor()
        assert executor._workspace_root is None
        # Should not raise
        result = executor._validate_path_no_traversal("/etc/passwd")
        assert result == "/etc/passwd"

    def test_set_workspace_root_none_disables_check(self) -> None:
        """Setting workspace_root to None disables the check."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            executor.set_workspace_root(str(td))
            assert executor._workspace_root is not None
            executor.set_workspace_root(None)
            assert executor._workspace_root is None
            # Should not raise after disabling
            executor._validate_path_no_traversal("/etc/passwd")

    def test_workspace_root_via_constructor(self) -> None:
        """Setting workspace_root via setter affects path validation."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "safe").mkdir()
            executor.set_workspace_root(str(root))
            # Under root — OK
            executor._validate_path_no_traversal(str(root / "safe"))
            # Outside root — rejected
            try:
                executor._validate_path_no_traversal("/etc/passwd")
                assert False, "Expected PermissionError"
            except PermissionError:
                pass

    def test_execute_rejects_traversal_on_real_adapter(self) -> None:
        """Executor.execute() blocks path traversal before calling adapter."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            from sdlc.adapters.base import ToolAdapter, ToolCapability

            class FakeAdapter(ToolAdapter):
                name = "test_traversal"
                capability = ToolCapability.SANDBOX
                async def validate(self, task): return True
                async def execute(self, task):
                    # This should never be called if traversal is blocked
                    return {"passed": True, "returncode": 0}
                async def healthcheck(self): return True

            executor.register(FakeAdapter())
            import asyncio
            result = asyncio.run(executor.execute(
                "test_traversal",
                {"path": str(root / ".." / "etc" / "passwd")},
            ))
            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "traversal" in result.errors.lower()

    def test_execute_allows_valid_path(self) -> None:
        """Executor.execute() allows valid paths within workspace."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            (root / "valid.py").write_text("x = 1\n")
            from sdlc.adapters.base import ToolAdapter, ToolCapability

            class FakeAdapter(ToolAdapter):
                name = "test_valid_path"
                capability = ToolCapability.SANDBOX
                async def validate(self, task): return True
                async def execute(self, task): return {"passed": True, "returncode": 0}
                async def healthcheck(self): return True

            executor.register(FakeAdapter())
            import asyncio
            result = asyncio.run(executor.execute(
                "test_valid_path",
                {"path": str(root / "valid.py")},
            ))
            assert result.passed is True

    def test_traversal_via_deeply_nested_escape(self) -> None:
        """Deeply nested .. escapes are also blocked."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            # Multiple levels of escaping
            traversal = str(root / "a" / "b" / ".." / ".." / ".." / ".." / "tmp" / "evil")
            try:
                executor._validate_path_no_traversal(traversal)
                assert False, "Expected PermissionError"
            except PermissionError:
                pass

    def test_symlink_outside_workspace_rejected(self) -> None:
        """A symlink inside workspace pointing outside is rejected."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            outside = Path(td + "_outside")
            outside.mkdir()
            outside_file = outside / "secret.txt"
            outside_file.write_text("secret\n")
            link = root / "link_to_outside"
            try:
                link.symlink_to(outside_file)
            except OSError:
                # Symlinks may not be supported on some platforms
                return
            try:
                executor._validate_path_no_traversal(str(link))
                assert False, "Expected PermissionError"
            except PermissionError:
                pass
            finally:
                outside_file.unlink()
                outside.rmdir()

    def test_load_sandbox_config_sets_workspace_root(self) -> None:
        """load_sandbox_config reads workspace_root from YAML."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: true\n"
                "denied_paths: []\n"
                "readonly_paths: []\n"
                "writable_paths: []\n"
                f"workspace_root: {td}\n"
            )
            executor.load_sandbox_config(str(config_path))
            assert executor._workspace_root is not None
            assert Path(executor._workspace_root).resolve() == Path(td).resolve()

    def test_load_sandbox_config_no_workspace_root(self) -> None:
        """load_sandbox_config without workspace_root leaves it as None."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: true\n"
                "denied_paths: []\n"
            )
            executor.load_sandbox_config(str(config_path))
            assert executor._workspace_root is None

    def test_relative_path_within_workspace_accepted(self) -> None:
        """A relative path that resolves within workspace is accepted."""
        executor = ToolExecutor()
        with tempfile.TemporaryDirectory() as td:
            old_cwd = Path.cwd()
            try:
                root = Path(td)
                os.chdir(str(root))
                executor.set_workspace_root(str(root))
                (root / "subdir").mkdir()
                (root / "subdir" / "file.py").write_text("x = 1\n")
                # Relative path
                safe = executor._validate_path_no_traversal("subdir/file.py")
                assert Path(safe).resolve() == (root / "subdir" / "file.py").resolve()
            finally:
                os.chdir(str(old_cwd))


class TestSandboxIntegration:
    """Integration tests: sandbox blocks path traversal with full sandbox configuration.

    Tests the combined interaction of workspace_root path traversal protection,
    sandbox path restrictions (denied/readonly paths), permission governance,
    and the binary file guard working together through execute().
    """

    @pytest.mark.asyncio
    async def test_full_sandbox_blocks_path_traversal(self) -> None:
        """Full sandbox config blocks path traversal before adapter.execute()."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        executor.configure_sandbox(
            enabled=True,
            denied_paths=["/etc", "/sys"],
            readonly_paths=["/usr"],
            writable_paths=["/tmp"],
        )
        governor = FilePermissionGovernor(default_deny=False)
        executor.set_permission_governor(governor)

        class FakeAdapter(ToolAdapter):
            name = "test_full_sandbox"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))

            # Path that escapes workspace via ..
            traversal_path = str(root / "subdir" / ".." / ".." / "etc" / "passwd")
            result = await executor.execute("test_full_sandbox", {"path": traversal_path})

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "traversal" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_full_sandbox_allows_valid_workspace_path(self) -> None:
        """Full sandbox allows valid paths within the workspace."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        executor.configure_sandbox(
            enabled=True,
            denied_paths=["/etc", "/sys"],
            readonly_paths=["/usr"],
            writable_paths=["/tmp"],
        )
        governor = FilePermissionGovernor(default_deny=False)
        executor.set_permission_governor(governor)

        class FakeAdapter(ToolAdapter):
            name = "test_full_sandbox_allow"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            (root / "valid.py").write_text("x = 1\n")

            result = await executor.execute(
                "test_full_sandbox_allow",
                {"path": str(root / "valid.py")},
            )
            assert result.passed is True

    @pytest.mark.asyncio
    async def test_full_sandbox_adapter_not_called_on_traversal(self) -> None:
        """Adapter.execute() is never called when full sandbox blocks traversal."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        executor.configure_sandbox(
            enabled=True,
            denied_paths=["/etc", "/sys"],
            readonly_paths=["/usr"],
            writable_paths=["/tmp"],
        )
        governor = FilePermissionGovernor(default_deny=False)
        executor.set_permission_governor(governor)

        adapter_called = False

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_no_call"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task):
                nonlocal adapter_called
                adapter_called = True
                return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))

            traversal_path = str(root / ".." / ".." / "tmp" / "evil")
            result = await executor.execute("test_sandbox_no_call", {"path": traversal_path})

            assert result.passed is False
            assert adapter_called is False

    @pytest.mark.asyncio
    async def test_full_sandbox_blocks_restricted_path(self) -> None:
        """Full sandbox also blocks paths under denied/restricted paths within workspace."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_restricted"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            secret_dir = root / "secret"
            secret_dir.mkdir()
            (secret_dir / "key.txt").write_text("secret\n")

            # Configure sandbox with a denied path that's inside the workspace
            executor.configure_sandbox(
                enabled=True,
                denied_paths=[str(secret_dir)],
                readonly_paths=[],
                writable_paths=[str(root)],
            )
            governor = FilePermissionGovernor(default_deny=False)
            executor.set_permission_governor(governor)
            executor.set_workspace_root(str(root))

            # Path under denied path but within workspace - should be blocked
            result = await executor.execute(
                "test_sandbox_restricted",
                {"path": str(secret_dir / "key.txt")},
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "restricted" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_full_sandbox_restricted_adapter_not_called(self) -> None:
        """Adapter.execute() is never called when sandbox blocks restricted path within workspace."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()

        adapter_called = False

        class FakeAdapter(ToolAdapter):
            name = "test_sandbox_restricted_no_call"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task):
                nonlocal adapter_called
                adapter_called = True
                return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            secret_dir = root / "secret"
            secret_dir.mkdir()
            (secret_dir / "key.txt").write_text("secret\n")

            executor.configure_sandbox(
                enabled=True,
                denied_paths=[str(secret_dir)],
                readonly_paths=[],
                writable_paths=[str(root)],
            )
            governor = FilePermissionGovernor(default_deny=False)
            executor.set_permission_governor(governor)
            executor.set_workspace_root(str(root))

            result = await executor.execute(
                "test_sandbox_restricted_no_call",
                {"path": str(secret_dir / "key.txt")},
            )

            assert result.passed is False
            assert adapter_called is False


class TestFilePermissionGovernor:
    """Tests for FilePermissionGovernor — rule-based path permission checking."""

    def test_default_deny_blocks_unknown_paths(self) -> None:
        """default_deny=True blocks paths that don't match any rule."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        assert gov.check_write("/some/unknown/path") is False

    def test_default_allow_permits_unknown_paths(self) -> None:
        """default_deny=False permits paths that don't match any rule."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=False)
        assert gov.check_write("/some/unknown/path") is True

    def test_allow_rule_overrides_default_deny(self) -> None:
        """Explicit allow rule permits path under default-deny."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/workspace/src/**")
        assert gov.check_write("/workspace/src/main.py") is True
        assert gov.check_write("/workspace/tests/test_main.py") is False

    def test_deny_rule_overrides_default_allow(self) -> None:
        """Explicit deny rule blocks path under default-allow."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=False)
        gov.add_deny_rule("**/secrets/**")
        assert gov.check_write("/workspace/src/main.py") is True
        assert gov.check_write("/workspace/secrets/token.txt") is False

    def test_first_matching_rule_wins(self) -> None:
        """Rules are evaluated in order; first match wins."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_rule("/workspace/**", "allow")
        gov.add_rule("/workspace/blocked/**", "deny")
        # The allow rule matches first, so even blocked subpaths are allowed
        assert gov.check_write("/workspace/blocked/file.txt") is True

    def test_operation_specific_rules(self) -> None:
        """Rules can be scoped to specific operations."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/workspace/src/**", operation="read")
        gov.add_deny_rule("/workspace/src/**", operation="write")

        assert gov.check("/workspace/src/main.py", "read") is True
        assert gov.check("/workspace/src/main.py", "write") is False

    def test_invalid_permission_raises(self) -> None:
        """Creating a rule with invalid permission raises ValueError."""
        from sdlc.runtime.permission_governor import PermissionRule

        try:
            PermissionRule("/path", "invalid_permission")
            assert False, "Expected ValueError"
        except ValueError:
            pass

    def test_assert_write_permitted_raises_on_deny(self) -> None:
        """assert_write_permitted raises PermissionDenied for denied paths."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor, PermissionDenied

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/allowed/**")

        try:
            gov.assert_write_permitted("/blocked/path")
            assert False, "Expected PermissionDenied"
        except PermissionDenied:
            pass

        # Should not raise for allowed path
        gov.assert_write_permitted("/allowed/file.txt")

    def test_clear_rules_removes_all(self) -> None:
        """clear_rules removes all rules, reverting to default behavior."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/workspace/**")
        assert gov.check_write("/workspace/file.py") is True

        gov.clear_rules()
        assert gov.check_write("/workspace/file.py") is False

    def test_configure_from_dict(self) -> None:
        """configure_from_dict builds rules from a dictionary."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor()
        gov.configure_from_dict({
            "default_deny": True,
            "rules": [
                {"pattern": "/workspace/src/**", "permission": "allow", "operation": "write"},
                {"pattern": "/workspace/secrets/**", "permission": "deny", "operation": "write"},
            ],
        })

        assert gov.check_write("/workspace/src/main.py") is True
        assert gov.check_write("/workspace/secrets/key.txt") is False
        assert gov.check_write("/other/file.txt") is False

    def test_configure_from_yaml(self) -> None:
        """configure_from_yaml loads rules from a YAML file."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "permissions.yaml"
            config_path.write_text(
                "default_deny: true\n"
                "rules:\n"
                "  - pattern: /workspace/src/**\n"
                "    permission: allow\n"
                "    operation: write\n"
                "  - pattern: '*.secret'\n"
                "    permission: deny\n"
                "    operation: write\n"
            )

            gov = FilePermissionGovernor()
            loaded = gov.configure_from_yaml(str(config_path))
            assert loaded is True
            assert gov.check_write("/workspace/src/app.py") is True
            assert gov.check_write("/workspace/data.secret") is False

    def test_configure_from_yaml_missing_file(self) -> None:
        """configure_from_yaml returns False for missing file without error."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor()
        loaded = gov.configure_from_yaml("/nonexistent/path.yaml")
        assert loaded is False

    def test_stats_returns_config_summary(self) -> None:
        """stats() returns a dict with rule count and details."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/workspace/src/**")
        gov.add_deny_rule("**/secrets/**")

        s = gov.stats()
        assert s["default_deny"] is True
        assert s["rule_count"] == 2
        assert len(s["rules"]) == 2

    def test_wildcard_operation_matches_all(self) -> None:
        """Operation '*' matches any operation type."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        gov = FilePermissionGovernor(default_deny=True)
        gov.add_allow_rule("/workspace/**", operation="*")

        assert gov.check("/workspace/file.txt", "read") is True
        assert gov.check("/workspace/file.txt", "write") is True
        assert gov.check("/workspace/file.txt", "execute") is True


class TestPermissionGovernorIntegration:
    """Tests for ToolExecutor integration with FilePermissionGovernor."""

    @pytest.mark.asyncio
    async def test_permission_denied_during_execute(self) -> None:
        """ToolExecutor.execute() rejects paths denied by governor."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        governor = FilePermissionGovernor(default_deny=True)
        governor.add_allow_rule("/workspace/src/**")

        executor = ToolExecutor()
        executor.set_permission_governor(governor)

        class FakeAdapter(ToolAdapter):
            name = "test_perm"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        # Path not matching allow rule should be denied
        result = await executor.execute("test_perm", {"path": "/workspace/secrets/key.txt"})
        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "permission" in result.errors.lower()

        # Path matching allow rule should pass
        result = await executor.execute("test_perm", {"path": "/workspace/src/main.py"})
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_no_governor_allows_all(self) -> None:
        """Without a governor, all paths are allowed during execute()."""
        executor = ToolExecutor()

        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_no_gov"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        # Should pass since no governor is attached
        result = await executor.execute("test_no_gov", {"path": "/etc/passwd"})
        assert result.passed is True

    @pytest.mark.asyncio
    async def test_set_permission_governor_none_disables_check(self) -> None:
        """Setting governor to None disables permission checks."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        governor = FilePermissionGovernor(default_deny=True)
        executor = ToolExecutor()
        executor.set_permission_governor(governor)

        # Should be denied with strict governor
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_disable"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        result = await executor.execute("test_disable", {"path": "/unknown/path"})
        assert result.passed is False

        # Disable governor
        executor.set_permission_governor(None)
        result = await executor.execute("test_disable", {"path": "/unknown/path"})
        assert result.passed is True

    def test_get_permission_governor_returns_set_value(self) -> None:
        """get_permission_governor returns the governor that was set."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        governor = FilePermissionGovernor()
        executor = ToolExecutor()
        assert executor.get_permission_governor() is None

        executor.set_permission_governor(governor)
        assert executor.get_permission_governor() is governor

    def test_check_write_permission_delegates_to_governor(self) -> None:
        """check_write_permission on executor delegates to governor."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        governor = FilePermissionGovernor(default_deny=True)
        governor.add_allow_rule("/allowed/**")

        executor = ToolExecutor()
        executor.set_permission_governor(governor)

        assert executor.check_write_permission("/allowed/file.py") is True
        assert executor.check_write_permission("/denied/file.py") is False

    def test_check_write_permission_no_governor_returns_true(self) -> None:
        """check_write_permission returns True when no governor is set."""
        executor = ToolExecutor()
        assert executor.check_write_permission("/any/path") is True

    @pytest.mark.asyncio
    async def test_sandbox_yaml_loads_permission_rules(self) -> None:
        """load_sandbox_config reads permission_rules from YAML and configures governor."""
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        governor = FilePermissionGovernor(default_deny=True)
        executor.set_permission_governor(governor)

        # Enable sandbox too so it doesn't interfere
        executor.configure_sandbox(enabled=False)

        with tempfile.TemporaryDirectory() as td:
            config_path = Path(td) / "sandbox.yaml"
            config_path.write_text(
                "enabled: false\n"
                "permission_rules:\n"
                "  default_deny: true\n"
                "  rules:\n"
                "    - pattern: /workspace/src/**\n"
                "      permission: allow\n"
                "      operation: write\n"
            )
            executor.load_sandbox_config(str(config_path))

        assert executor.get_permission_governor() is not None
        assert executor.check_write_permission("/workspace/src/app.py") is True
        assert executor.check_write_permission("/workspace/secrets/key.txt") is False

    @pytest.mark.asyncio
    async def test_permission_denied_before_adapter_execution(self) -> None:
        """Permission check happens before adapter.execute() is called."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        governor = FilePermissionGovernor(default_deny=True)
        executor = ToolExecutor()
        executor.set_permission_governor(governor)

        adapter_called = False

        class FakeAdapter(ToolAdapter):
            name = "test_never_called"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task):
                nonlocal adapter_called
                adapter_called = True
                return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())
        result = await executor.execute("test_never_called", {"path": "/some/path"})

        assert result.passed is False
        assert adapter_called is False  # Adapter should never be called


class TestBinaryGuard:
    """Tests for binary file guard — prevents tool execution on binary files."""

    def test_is_binary_content_with_null_byte(self) -> None:
        """Content containing a null byte is detected as binary."""
        assert is_binary_content(b"hello\x00world") is True

    def test_is_binary_content_plain_text(self) -> None:
        """Plain text without null bytes is not binary."""
        assert is_binary_content(b"hello world") is False

    def test_is_binary_content_empty(self) -> None:
        """Empty content is not binary."""
        assert is_binary_content(b"") is False

    def test_is_binary_content_large_binary(self) -> None:
        """Large binary data with null byte within 8 KiB is detected."""
        data = bytearray(b"\xFF" * 16384)
        data[4096] = 0x00  # null within first 8 KiB
        assert is_binary_content(bytes(data)) is True

    def test_is_binary_content_null_past_window(self) -> None:
        """Null byte beyond the 8 KiB window is not detected."""
        data = bytearray(b"\xFF" * 16384)
        data[12000] = 0x00  # null past 8 KiB window
        assert is_binary_content(bytes(data)) is False

    def test_is_binary_file_with_binary_content(self) -> None:
        """A file with null bytes is detected as binary."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "data.bin"
            fpath.write_bytes(b"\x00\x01\x02\x03\x90\xff")
            assert is_binary_file(str(fpath)) is True

    def test_is_binary_file_with_text(self) -> None:
        """A plain text file is not detected as binary."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "readme.txt"
            fpath.write_text("Hello, world!\n")
            assert is_binary_file(str(fpath)) is False

    def test_is_binary_file_python_source(self) -> None:
        """A .py file is not detected as binary."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "main.py"
            fpath.write_text("x = 1\n")
            assert is_binary_file(str(fpath)) is False

    def test_is_binary_file_nonexistent(self) -> None:
        """A non-existent file returns False without error."""
        assert is_binary_file("/nonexistent/file.bin") is False

    def test_is_binary_file_empty_file(self) -> None:
        """An empty file is not binary."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "empty.txt"
            fpath.write_text("")
            assert is_binary_file(str(fpath)) is False

    def test_is_binary_file_utf8_with_bom(self) -> None:
        """UTF-8 with BOM (\\xef\\xbb\\xbf) is not binary — BOM bytes are not null."""
        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "bom.txt"
            fpath.write_bytes(b"\xef\xbb\xbfHello")
            assert is_binary_file(str(fpath)) is False

    @pytest.mark.asyncio
    async def test_execute_on_binary_file_is_blocked(self) -> None:
        """ToolExecutor.execute() blocks execution on existing binary files."""
        executor = ToolExecutor()
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_binary_block"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "data.bin"
            fpath.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute("test_binary_block", {"path": str(fpath)})
            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "binary" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_execute_on_text_file_is_allowed(self) -> None:
        """ToolExecutor.execute() allows execution on text files."""
        executor = ToolExecutor()
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_text_allow"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "main.py"
            fpath.write_text("x = 1\n")

            result = await executor.execute("test_text_allow", {"path": str(fpath)})
            assert result.passed is True

    @pytest.mark.asyncio
    async def test_execute_on_new_file_is_allowed(self) -> None:
        """ToolExecutor.execute() allows execution on non-existent (new) paths."""
        executor = ToolExecutor()
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        class FakeAdapter(ToolAdapter):
            name = "test_new_file"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            new_path = Path(td) / "does_not_exist.py"

            result = await executor.execute("test_new_file", {"path": str(new_path)})
            assert result.passed is True

    @pytest.mark.asyncio
    async def test_binary_block_priority_over_execution(self) -> None:
        """Binary guard blocks before adapter.execute() is called."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability

        adapter_called = False

        class FakeAdapter(ToolAdapter):
            name = "test_binary_never_called"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task):
                nonlocal adapter_called
                adapter_called = True
                return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor = ToolExecutor()
        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            fpath = Path(td) / "data.bin"
            fpath.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute("test_binary_never_called", {"path": str(fpath)})
            assert result.passed is False
            assert adapter_called is False  # Adapter was never called


class TestBinaryGuardWriteIntegration:
    """Integration tests: binary guard blocks binary writes with full sandbox configuration.

    These tests verify the binary guard interacts correctly with the full
    ToolExecutor stack (sandbox + workspace root + permission governor).
    Two smoke tests are sufficient since the guard logic itself is thoroughly
    tested in TestBinaryGuard (15 unit tests).
    """

    @pytest.mark.asyncio
    async def test_binary_write_blocked_in_full_stack(self) -> None:
        """Binary write is blocked when sandbox, workspace root, and governor are configured."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        executor.configure_sandbox(
            enabled=True,
            denied_paths=["/etc", "/sys"],
            readonly_paths=["/usr"],
            writable_paths=["/tmp"],
        )
        governor = FilePermissionGovernor(default_deny=False)
        executor.set_permission_governor(governor)

        adapter_called = False

        class FakeAdapter(ToolAdapter):
            name = "test_binary_integration"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task):
                nonlocal adapter_called
                adapter_called = True
                return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            binary_file = root / "data.bin"
            binary_file.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute(
                "test_binary_integration",
                {"path": str(binary_file)},
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "binary" in result.errors.lower()
            assert adapter_called is False  # Guard blocks before adapter is called

    @pytest.mark.asyncio
    async def test_text_write_allowed_in_full_stack(self) -> None:
        """Text file write is allowed when sandbox, workspace root, and governor are configured."""
        from sdlc.adapters.base import ToolAdapter, ToolCapability
        from sdlc.runtime.permission_governor import FilePermissionGovernor

        executor = ToolExecutor()
        executor.configure_sandbox(
            enabled=True,
            denied_paths=["/etc", "/sys"],
            readonly_paths=["/usr"],
            writable_paths=["/tmp"],
        )
        governor = FilePermissionGovernor(default_deny=False)
        executor.set_permission_governor(governor)

        class FakeAdapter(ToolAdapter):
            name = "test_text_integration"
            capability = ToolCapability.SANDBOX
            async def validate(self, task): return True
            async def execute(self, task): return {"passed": True, "returncode": 0}
            async def healthcheck(self): return True

        executor.register(FakeAdapter())

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            text_file = root / "main.py"
            text_file.write_text("x = 1\n")

            result = await executor.execute(
                "test_text_integration",
                {"path": str(text_file)},
            )

            assert result.passed is True


class TestRealSandboxPathTraversalIntegration:
    """Integration tests: real SandboxAdapter blocks path traversal through ToolExecutor.

    Unlike TestSandboxIntegration (which uses FakeAdapter), these tests use the
    actual SandboxAdapter to verify the full call chain from ToolExecutor.execute()
    through the real adapter — confirming path traversal protection works correctly
    in a fully integrated setup.
    """

    @pytest.mark.asyncio
    async def test_real_sandbox_blocks_path_traversal(self) -> None:
        """Real SandboxAdapter with workspace root blocks path traversal."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))

            result = await executor.execute(
                "sandbox",
                {
                    "command": "echo vulnerable",
                    "path": str(root / "subdir" / ".." / ".." / "etc" / "passwd"),
                },
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "traversal" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_real_sandbox_allows_valid_workspace_path(self) -> None:
        """Real SandboxAdapter allows commands with paths within workspace."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            (root / "valid.py").write_text("x = 1\n")

            result = await executor.execute(
                "sandbox",
                {"command": "echo ok", "path": str(root / "valid.py")},
            )

            assert result.passed is True

    @pytest.mark.asyncio
    async def test_real_sandbox_adapter_not_called_on_traversal(self) -> None:
        """Real SandboxAdapter.execute() is never called when traversal is blocked."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        original_execute = sandbox.execute
        adapter_called = False

        async def tracking_execute(task):
            nonlocal adapter_called
            adapter_called = True
            return await original_execute(task)

        sandbox.execute = tracking_execute
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))

            result = await executor.execute(
                "sandbox",
                {
                    "command": "echo vulnerable",
                    "path": str(root / ".." / ".." / "tmp" / "evil"),
                },
            )

            assert result.passed is False
            assert adapter_called is False

    @pytest.mark.asyncio
    async def test_real_sandbox_blocks_deep_nested_escape(self) -> None:
        """Real SandboxAdapter blocks deeply nested .. path traversal."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))

            # Multiple levels of escaping
            result = await executor.execute(
                "sandbox",
                {
                    "command": "cat /etc/shadow",
                    "path": str(root / "a" / "b" / ".." / ".." / ".." / ".." / "etc" / "shadow"),
                },
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "traversal" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_real_sandbox_allows_path_without_traversal(self) -> None:
        """Real SandboxAdapter allows commands with no path traversal."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            (root / "subdir").mkdir()
            (root / "subdir" / "test.py").write_text("x = 1\n")

            result = await executor.execute(
                "sandbox",
                {"command": "echo ok", "path": str(root / "subdir" / "test.py")},
            )

            assert result.passed is True


class TestRealSandboxBinaryWriteIntegration:
    """Integration tests: real SandboxAdapter blocks binary file writes through ToolExecutor.

    Unlike TestBinaryGuardWriteIntegration (which uses FakeAdapter), these tests use
    the actual SandboxAdapter to confirm the binary guard is enforced in a fully
    integrated call chain. Four tests cover blocking, adapter not called (the critical
    missing check), text file whitelist, and new file allowance — the guard logic
    itself is thoroughly covered by TestBinaryGuard (15 unit tests).
    """

    @pytest.mark.asyncio
    async def test_real_sandbox_blocks_binary_write(self) -> None:
        """Real SandboxAdapter blocks execution on binary files (with workspace root)."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            binary_file = root / "data.bin"
            binary_file.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute(
                "sandbox",
                {"command": "echo would write", "path": str(binary_file)},
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "binary" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_real_sandbox_blocks_binary_without_workspace_root(self) -> None:
        """Real SandboxAdapter blocks binary even without workspace root set."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            binary_file = Path(td) / "data.bin"
            binary_file.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute(
                "sandbox",
                {"command": "echo harmful", "path": str(binary_file)},
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "binary" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_real_sandbox_adapter_not_called_on_binary_block(self) -> None:
        """Real SandboxAdapter.execute() is never called when binary guard blocks.

        This is the critical integration guardrail — regressions that reorder the
        guard checks after the adapter call are caught here.
        """
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        original_execute = sandbox.execute
        adapter_called = False

        async def tracking_execute(task: dict) -> dict:
            nonlocal adapter_called
            adapter_called = True
            return await original_execute(task)

        sandbox.execute = tracking_execute
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            binary_file = root / "data.bin"
            binary_file.write_bytes(b"\x00\x01\x02\x03")

            result = await executor.execute(
                "sandbox",
                {"command": "echo would write", "path": str(binary_file)},
            )

            assert result.passed is False
            assert result.failure_class == "permanent"
            assert "binary" in result.errors.lower()
            assert adapter_called is False, (
                "Real SandboxAdapter.execute() was called despite binary guard — "
                "guard checks must happen before adapter invocation"
            )

    @pytest.mark.asyncio
    async def test_real_sandbox_allows_text_file_write(self) -> None:
        """Real SandboxAdapter allows execution on text files (binary guard does not block)."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            text_file = root / "main.py"
            text_file.write_text("x = 1\n")

            result = await executor.execute(
                "sandbox",
                {"command": "echo ok", "path": str(text_file)},
            )

            assert result.passed is True

    @pytest.mark.asyncio
    async def test_real_sandbox_allows_new_file_write(self) -> None:
        """Real SandboxAdapter allows execution on non-existent (new) paths."""
        executor = ToolExecutor()
        sandbox = SandboxAdapter(config=SandboxConfig(enabled=False))
        executor.register(sandbox)

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            executor.set_workspace_root(str(root))
            new_path = root / "does_not_exist.py"

            result = await executor.execute(
                "sandbox",
                {"command": "echo ok", "path": str(new_path)},
            )

            assert result.passed is True
