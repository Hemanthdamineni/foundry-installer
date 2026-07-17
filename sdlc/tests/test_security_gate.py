"""Tests for the security scanning gate — optional semgrep/bandit wrapper.

Tests cover:
- Enable/disable via environment variable
- Tool selection via environment variable
- Minimum severity configuration
- Severity filtering logic
- The public ``run_security_gate`` async function
- Integration with the tool gate system (``_run_security_gate`` in phase.py)
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sdlc.runtime import security_gate
from sdlc.runtime.security_gate import (
    ENV_ENABLED,
    ENV_TOOL,
    ENV_MIN_SEVERITY,
    DEFAULT_MIN_SEVERITY,
    SEVERITY_ORDER,
)
from sdlc.runtime.tool_gate import GateResult, ToolGate
from sdlc.runtime.tools.phase import _run_security_gate


# ── is_enabled ───────────────────────────────────────────────────────────────


class TestSecurityGateIsEnabled:
    """Tests for ``security_gate.is_enabled()``."""

    def test_disabled_by_default(self) -> None:
        """is_enabled returns False when env var is not set."""
        assert security_gate.is_enabled() is False

    def test_enabled_with_1(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is '1'."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        assert security_gate.is_enabled() is True

    def test_enabled_with_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'true'."""
        monkeypatch.setenv(ENV_ENABLED, "true")
        assert security_gate.is_enabled() is True

    def test_enabled_with_yes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'yes'."""
        monkeypatch.setenv(ENV_ENABLED, "yes")
        assert security_gate.is_enabled() is True

    def test_enabled_with_enabled(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'enabled'."""
        monkeypatch.setenv(ENV_ENABLED, "enabled")
        assert security_gate.is_enabled() is True

    def test_disabled_with_0(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is '0'."""
        monkeypatch.setenv(ENV_ENABLED, "0")
        assert security_gate.is_enabled() is False

    def test_disabled_with_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is 'off'."""
        monkeypatch.setenv(ENV_ENABLED, "off")
        assert security_gate.is_enabled() is False

    def test_disabled_with_random_string(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """is_enabled returns False for unrecognised values."""
        monkeypatch.setenv(ENV_ENABLED, "maybe")
        assert security_gate.is_enabled() is False


# ── get_tool ─────────────────────────────────────────────────────────────────


class TestSecurityGateGetTool:
    """Tests for ``security_gate.get_tool()``."""

    def test_default_tool(self) -> None:
        """get_tool returns 'auto' by default."""
        assert security_gate.get_tool() == "auto"

    def test_semgrep_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_tool returns 'semgrep' when configured."""
        monkeypatch.setenv(ENV_TOOL, "semgrep")
        assert security_gate.get_tool() == "semgrep"

    def test_bandit_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_tool returns 'bandit' when configured."""
        monkeypatch.setenv(ENV_TOOL, "bandit")
        assert security_gate.get_tool() == "bandit"

    def test_auto_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_tool returns 'auto' when configured."""
        monkeypatch.setenv(ENV_TOOL, "auto")
        assert security_gate.get_tool() == "auto"

    def test_unknown_tool_falls_back(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Unknown tool value falls back to 'auto'."""
        monkeypatch.setenv(ENV_TOOL, "unknown-tool")
        assert security_gate.get_tool() == "auto"

    def test_tool_is_case_insensitive(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Tool name comparison is case-insensitive."""
        monkeypatch.setenv(ENV_TOOL, "SEMGREP")
        assert security_gate.get_tool() == "semgrep"


# ── get_min_severity ─────────────────────────────────────────────────────────


class TestSecurityGateGetMinSeverity:
    """Tests for ``security_gate.get_min_severity()``."""

    def test_default_min_severity(self) -> None:
        """get_min_severity returns the default when env var is not set."""
        assert security_gate.get_min_severity() == DEFAULT_MIN_SEVERITY

    def test_critical_severity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_min_severity accepts 'critical'."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "critical")
        assert security_gate.get_min_severity() == "critical"

    def test_high_severity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_min_severity accepts 'high'."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "high")
        assert security_gate.get_min_severity() == "high"

    def test_medium_severity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_min_severity accepts 'medium'."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "medium")
        assert security_gate.get_min_severity() == "medium"

    def test_low_severity(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_min_severity accepts 'low'."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "low")
        assert security_gate.get_min_severity() == "low"

    def test_invalid_severity_falls_back(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An invalid severity falls back to the default."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "extreme")
        assert security_gate.get_min_severity() == DEFAULT_MIN_SEVERITY

    def test_severity_is_case_insensitive(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Severity comparison is case-insensitive."""
        monkeypatch.setenv(ENV_MIN_SEVERITY, "HIGH")
        assert security_gate.get_min_severity() == "high"


# ── _meets_min_severity ──────────────────────────────────────────────────────


class TestMeetsMinSeverity:
    """Tests for ``security_gate._meets_min_severity()``."""

    def test_critical_meets_critical(self) -> None:
        assert security_gate._meets_min_severity("critical", "critical") is True

    def test_critical_meets_medium(self) -> None:
        assert security_gate._meets_min_severity("critical", "medium") is True

    def test_low_does_not_meet_medium(self) -> None:
        assert security_gate._meets_min_severity("low", "medium") is False

    def test_low_meets_low(self) -> None:
        assert security_gate._meets_min_severity("low", "low") is True

    def test_high_does_not_meet_critical(self) -> None:
        assert security_gate._meets_min_severity("high", "critical") is False

    def test_unknown_severity_does_not_meet_any(self) -> None:
        assert security_gate._meets_min_severity("unknown", "low") is False

    def test_medium_meets_low(self) -> None:
        assert security_gate._meets_min_severity("medium", "low") is True


# ── _severity_index ──────────────────────────────────────────────────────────


class TestSeverityIndex:
    """Tests for ``security_gate._severity_index()``."""

    def test_critical_index(self) -> None:
        assert security_gate._severity_index("critical") == 0

    def test_high_index(self) -> None:
        assert security_gate._severity_index("high") == 1

    def test_medium_index(self) -> None:
        assert security_gate._severity_index("medium") == 2

    def test_low_index(self) -> None:
        assert security_gate._severity_index("low") == 3

    def test_unknown_index(self) -> None:
        assert security_gate._severity_index("unknown") == len(SEVERITY_ORDER)

    def test_case_insensitive(self) -> None:
        assert security_gate._severity_index("CRITICAL") == 0


# ── _resolve_tool ────────────────────────────────────────────────────────────


class TestResolveTool:
    """Tests for ``security_gate._resolve_tool()``."""

    def test_no_tool_available_returns_none(self) -> None:
        """_resolve_tool returns None when no tool is available."""
        with (
            patch.object(security_gate, "_semgrep_available", return_value=False),
            patch.object(security_gate, "_bandit_available", return_value=False),
        ):
            assert security_gate._resolve_tool() is None

    def test_semgrep_auto_preferred(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With 'auto', semgrep is preferred when available."""
        monkeypatch.setenv(ENV_TOOL, "auto")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(security_gate, "_bandit_available", return_value=True),
        ):
            assert security_gate._resolve_tool() == "semgrep"

    def test_bandit_fallback(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With 'auto', bandit is used when semgrep is unavailable."""
        monkeypatch.setenv(ENV_TOOL, "auto")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=False),
            patch.object(security_gate, "_bandit_available", return_value=True),
        ):
            assert security_gate._resolve_tool() == "bandit"

    def test_semgrep_explicit(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With 'semgrep', only semgrep is used."""
        monkeypatch.setenv(ENV_TOOL, "semgrep")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(security_gate, "_bandit_available", return_value=False),
        ):
            assert security_gate._resolve_tool() == "semgrep"

    def test_semgrep_explicit_unavailable(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With 'semgrep' but unavailable, returns None."""
        monkeypatch.setenv(ENV_TOOL, "semgrep")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=False),
            patch.object(security_gate, "_bandit_available", return_value=True),
        ):
            assert security_gate._resolve_tool() is None

    def test_bandit_explicit(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """With 'bandit', only bandit is used."""
        monkeypatch.setenv(ENV_TOOL, "bandit")
        with (
            patch.object(security_gate, "_bandit_available", return_value=True),
            patch.object(security_gate, "_semgrep_available", return_value=False),
        ):
            assert security_gate._resolve_tool() == "bandit"


# ── run_security_gate ────────────────────────────────────────────────────────


class TestRunSecurityGate:
    """Tests for ``security_gate.run_security_gate()``."""

    @pytest.mark.asyncio
    async def test_disabled_returns_skipped(self) -> None:
        """Gate is skipped when not enabled."""
        result = await security_gate.run_security_gate(
            "security", "/tmp",
        )
        assert result.skipped is True
        assert result.passed is True
        assert "disabled" in result.skip_reason.lower()

    @pytest.mark.asyncio
    async def test_enabled_but_no_tool_skipped(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate is skipped when enabled but no tool is installed."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=False),
            patch.object(security_gate, "_bandit_available", return_value=False),
        ):
            result = await security_gate.run_security_gate(
                "security", "/tmp",
            )

        assert result.skipped is True
        assert result.passed is True
        assert "neither" in result.skip_reason.lower()

    @pytest.mark.asyncio
    async def test_nonexistent_workspace_fails(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate fails with permanent failure if workspace does not exist."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
        ):
            result = await security_gate.run_security_gate(
                "security", "/nonexistent/path/that/does/not/exist/xyz123",
            )

        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "not exist" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_semgrep_no_findings_passes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        """Gate passes when semgrep finds no issues."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "hello.py").write_text("# clean file\nx = 1\n")

        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(
                security_gate,
                "_run_semgrep",
                return_value=([], '{"results": []}', ""),
            ),
        ):
            result = await security_gate.run_security_gate(
                "security", str(tmp_path),
            )

        assert result.passed is True
        assert "No security findings" in result.output

    @pytest.mark.asyncio
    async def test_semgrep_findings_below_threshold_passes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        """Gate passes when findings are below the severity threshold."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        monkeypatch.setenv(ENV_MIN_SEVERITY, "high")

        findings = [
            {
                "tool": "semgrep",
                "severity": "low",
                "file": "src/foo.py",
                "line": 10,
                "check_id": "test.check",
                "message": "Low severity issue",
            },
        ]
        semgrep_output = json_findings_output(findings)

        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(
                security_gate,
                "_run_semgrep",
                return_value=(findings, semgrep_output, ""),
            ),
        ):
            result = await security_gate.run_security_gate(
                "security", str(tmp_path),
            )

        assert result.passed is True
        assert "filtered" in result.output.lower()

    @pytest.mark.asyncio
    async def test_semgrep_findings_above_threshold_fails(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        """Gate fails when findings meet or exceed the severity threshold."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        monkeypatch.setenv(ENV_MIN_SEVERITY, "medium")

        findings = [
            {
                "tool": "semgrep",
                "severity": "high",
                "file": "src/foo.py",
                "line": 10,
                "check_id": "test.high-issue",
                "message": "A high severity issue",
            },
        ]
        semgrep_output = json_findings_output(findings)

        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(
                security_gate,
                "_run_semgrep",
                return_value=(findings, semgrep_output, ""),
            ),
        ):
            result = await security_gate.run_security_gate(
                "security", str(tmp_path),
            )

        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "Found 1 security issue(s)" in result.output

    @pytest.mark.asyncio
    async def test_bandit_no_findings_passes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        """Gate passes when bandit finds no issues."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        monkeypatch.setenv(ENV_TOOL, "bandit")
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "hello.py").write_text("# clean file\nx = 1\n")

        with (
            patch.object(security_gate, "_bandit_available", return_value=True),
            patch.object(
                security_gate,
                "_run_bandit",
                return_value=([], '{"results": []}', ""),
            ),
        ):
            result = await security_gate.run_security_gate(
                "security", str(tmp_path),
            )

        assert result.passed is True
        assert "No security findings" in result.output

    @pytest.mark.asyncio
    async def test_unexpected_exception_handled(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
    ) -> None:
        """Unexpected exceptions return transient failure."""
        monkeypatch.setenv(ENV_ENABLED, "1")

        with (
            patch.object(security_gate, "_semgrep_available", return_value=True),
            patch.object(
                security_gate,
                "_run_semgrep",
                side_effect=PermissionError("Access denied"),
            ),
        ):
            result = await security_gate.run_security_gate(
                "security", str(tmp_path),
            )

        assert result.passed is False
        assert result.failure_class == "transient"
        assert "unexpected" in result.errors.lower() or "error" in result.errors.lower()


# ── _run_semgrep ─────────────────────────────────────────────────────────────


class TestRunSemgrep:
    """Tests for ``security_gate._run_semgrep()``."""

    def test_parse_semgrep_results(self) -> None:
        """Semgrep JSON output is parsed into structured findings."""
        output = json.dumps({
            "results": [
                {
                    "check_id": "python.lang.security.audit.eval-detected",
                    "path": "src/foo.py",
                    "start": {"line": 42},
                    "extra": {
                        "severity": "HIGH",
                        "message": "Detected eval() call",
                    },
                },
            ],
        })
        with (
            patch.object(security_gate.subprocess, "run", return_value=MagicMock(
                stdout=output, stderr="", returncode=0,
            )),
        ):
            findings, out, errs = security_gate._run_semgrep("/workspace")

        assert len(findings) == 1
        assert findings[0]["severity"] == "high"
        assert findings[0]["file"] == "src/foo.py"
        assert findings[0]["line"] == 42
        assert findings[0]["check_id"] == "python.lang.security.audit.eval-detected"

    def test_timeout_returns_empty(self) -> None:
        """Timeout during semgrep run returns empty findings."""
        with (
            patch.object(
                security_gate.subprocess, "run",
                side_effect=subprocess.TimeoutExpired(cmd="semgrep", timeout=120),
            ),
        ):
            findings, out, errs = security_gate._run_semgrep("/workspace")

        assert len(findings) == 0
        assert "timed out" in errs.lower()

    def test_file_not_found_returns_empty(self) -> None:
        """FileNotFoundError during semgrep run returns empty findings."""
        with (
            patch.object(
                security_gate.subprocess, "run",
                side_effect=FileNotFoundError(),
            ),
        ):
            findings, out, errs = security_gate._run_semgrep("/workspace")

        assert len(findings) == 0
        assert "not found" in errs.lower()


# ── _run_bandit ──────────────────────────────────────────────────────────────


class TestRunBandit:
    """Tests for ``security_gate._run_bandit()``."""

    def test_parse_bandit_results(self) -> None:
        """Bandit JSON output is parsed into structured findings."""
        output = json.dumps({
            "results": [
                {
                    "test_id": "B101",
                    "filename": "src/bar.py",
                    "line_number": 7,
                    "issue_severity": "MEDIUM",
                    "issue_text": "Use of assert detected",
                },
            ],
        })
        with (
            patch.object(security_gate.subprocess, "run", return_value=MagicMock(
                stdout=output, stderr="", returncode=0,
            )),
        ):
            findings, out, errs = security_gate._run_bandit("/workspace")

        assert len(findings) == 1
        assert findings[0]["severity"] == "medium"
        assert findings[0]["file"] == "src/bar.py"
        assert findings[0]["line"] == 7
        assert findings[0]["check_id"] == "B101"

    def test_timeout_returns_empty(self) -> None:
        """Timeout during bandit run returns empty findings."""
        with (
            patch.object(
                security_gate.subprocess, "run",
                side_effect=subprocess.TimeoutExpired(cmd="bandit", timeout=120),
            ),
        ):
            findings, out, errs = security_gate._run_bandit("/workspace")

        assert len(findings) == 0
        assert "timed out" in errs.lower()


# ── Integration: _run_security_gate in phase.py ──────────────────────────────


class TestPhaseRunSecurityGate:
    """Tests for the phase.py ``_run_security_gate`` wrapper."""

    @pytest.mark.asyncio
    async def test_wrapper_delegates_to_security_gate(self) -> None:
        """_run_security_gate delegates to security_gate.run_security_gate."""
        with patch.object(
            security_gate, "run_security_gate",
            new=AsyncMock(return_value=GateResult(
                gate="security", tool="security",
                passed=True, skipped=True,
                skip_reason="disabled",
            )),
        ) as mock_fn:
            result = await _run_security_gate("security", "/workspace")

        assert result.passed is True
        assert result.skipped is True
        mock_fn.assert_awaited_once_with("security", "/workspace")


# ── Gate order integration ──────────────────────────────────────────────────


class TestSecurityGateOrder:
    """Tests that the security gate is properly integrated in the tool gate system."""

    def test_security_in_default_gate_order(self) -> None:
        """The default gate order includes the security gate."""
        gate = ToolGate()
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        assert "security" in gate_names

    def test_security_position_is_after_coverage(self) -> None:
        """Security gate comes after coverage in the default gate order."""
        gate = ToolGate()
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        coverage_idx = gate_names.index("coverage")
        security_idx = gate_names.index("security")
        assert security_idx > coverage_idx

    def test_security_gate_can_be_excepted(self) -> None:
        """The security gate can be skipped via add_exception."""
        gate = ToolGate()
        gate.add_exception("Testing", "security")
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        assert "security" not in gate_names

    def test_security_excepted_for_coding(self) -> None:
        """Security is excepted during Coding phase."""
        gate = ToolGate()
        gate.add_exception("Coding", "security")
        gates = gate.get_gates_for_phase("Coding")
        gate_names = [g[0] for g in gates]
        assert "security" not in gate_names


# ── Helper ───────────────────────────────────────────────────────────────────


def json_findings_output(findings: list[dict]) -> str:
    """Build a semgrep-like JSON output string from findings list."""
    results = []
    for f in findings:
        result = {
            "check_id": f.get("check_id", "test.rule"),
            "path": f.get("file", ""),
            "start": {"line": f.get("line", 0)},
            "extra": {
                "severity": f.get("severity", "medium").upper(),
                "message": f.get("message", ""),
            },
        }
        results.append(result)
    return json.dumps({"results": results})
