"""Tests for the coverage gate — optional, configurable threshold.

Tests cover:
- Enable/disable via environment variable
- Threshold configuration via environment variable
- Coverage percentage parsing from coverage report output
- The public ``run_coverage_gate`` async function
- Integration with the tool gate system (``_run_coverage_gate`` in phase.py)
"""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sdlc.runtime import coverage_gate
from sdlc.runtime.coverage_gate import (
    ENV_ENABLED,
    ENV_THRESHOLD,
    DEFAULT_COVERAGE_THRESHOLD,
)
from sdlc.runtime.tool_gate import GateResult, ToolGate
from sdlc.runtime.tools.phase import _run_coverage_gate


# ── is_enabled ───────────────────────────────────────────────────────────────


class TestCoverageGateIsEnabled:
    """Tests for ``coverage_gate.is_enabled()``."""

    def test_disabled_by_default(self) -> None:
        """is_enabled returns False when env var is not set."""
        assert coverage_gate.is_enabled() is False

    def test_enabled_with_1(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is '1'."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        assert coverage_gate.is_enabled() is True

    def test_enabled_with_true(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'true'."""
        monkeypatch.setenv(ENV_ENABLED, "true")
        assert coverage_gate.is_enabled() is True

    def test_enabled_with_yes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns True when env var is 'yes'."""
        monkeypatch.setenv(ENV_ENABLED, "yes")
        assert coverage_gate.is_enabled() is True

    def test_disabled_with_0(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is '0'."""
        monkeypatch.setenv(ENV_ENABLED, "0")
        assert coverage_gate.is_enabled() is False

    def test_disabled_with_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """is_enabled returns False when env var is 'off'."""
        monkeypatch.setenv(ENV_ENABLED, "off")
        assert coverage_gate.is_enabled() is False

    def test_disabled_with_random_string(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """is_enabled returns False for unrecognised values."""
        monkeypatch.setenv(ENV_ENABLED, "maybe")
        assert coverage_gate.is_enabled() is False


# ── get_threshold ────────────────────────────────────────────────────────────


class TestCoverageGateGetThreshold:
    """Tests for ``coverage_gate.get_threshold()``."""

    def test_default_threshold(self) -> None:
        """get_threshold returns the default when env var is not set."""
        assert coverage_gate.get_threshold() == DEFAULT_COVERAGE_THRESHOLD

    def test_custom_threshold(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_threshold reads a custom value from the env var."""
        monkeypatch.setenv(ENV_THRESHOLD, "90.0")
        assert coverage_gate.get_threshold() == 90.0

    def test_int_threshold(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Integer threshold values are accepted."""
        monkeypatch.setenv(ENV_THRESHOLD, "75")
        assert coverage_gate.get_threshold() == 75.0

    def test_invalid_threshold_falls_back(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An unparseable threshold falls back to the default."""
        monkeypatch.setenv(ENV_THRESHOLD, "not-a-number")
        assert coverage_gate.get_threshold() == DEFAULT_COVERAGE_THRESHOLD

    def test_zero_threshold(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Zero is a valid (if useless) threshold."""
        monkeypatch.setenv(ENV_THRESHOLD, "0")
        assert coverage_gate.get_threshold() == 0.0


# ── _parse_coverage_percentage ───────────────────────────────────────────────


class TestParseCoveragePercentage:
    """Tests for ``coverage_gate._parse_coverage_percentage()``."""

    def test_typical_total_line(self) -> None:
        """Standard TOTAL line with percentage is parsed correctly."""
        report = (
            "Name                 Stmts   Miss  Cover\n"
            "-----------------------------------------\n"
            "sdlc/foo.py             10      2    80%\n"
            "sdlc/bar.py             20      5    75%\n"
            "-----------------------------------------\n"
            "TOTAL                   30      7    77%\n"
        )
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct == 77.0

    def test_100_percent(self) -> None:
        """100% coverage is correctly parsed."""
        report = (
            "TOTAL                   30      0   100%\n"
        )
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct == 100.0

    def test_zero_percent(self) -> None:
        """0% coverage is correctly parsed."""
        report = (
            "TOTAL                   30     30     0%\n"
        )
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct == 0.0

    def test_decimal_percentage(self) -> None:
        """Decimal coverage (e.g. 87.5%) is parsed correctly."""
        report = (
            "TOTAL                   40      5    87.5%\n"
        )
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct == 87.5

    def test_no_total_line(self) -> None:
        """None is returned when there is no TOTAL line."""
        report = "No data to report.\n"
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct is None

    def test_empty_report(self) -> None:
        """Empty report returns None."""
        pct = coverage_gate._parse_coverage_percentage("")
        assert pct is None

    def test_malformed_total_line(self) -> None:
        """A TOTAL line without enough columns returns None."""
        report = "TOTAL   nothing\n"
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct is None

    def test_total_line_with_trailing_whitespace(self) -> None:
        """TOTAL line with extra whitespace is handled."""
        report = (
            "TOTAL                   30      7    77%  \n"
        )
        pct = coverage_gate._parse_coverage_percentage(report)
        assert pct == 77.0


# ── _coverage_available ──────────────────────────────────────────────────────


class TestCoverageAvailable:
    """Tests for ``coverage_gate._coverage_available()``."""

    def test_returns_bool(self) -> None:
        """_coverage_available always returns a bool."""
        result = coverage_gate._coverage_available()
        assert isinstance(result, bool)


# ── run_coverage_gate ────────────────────────────────────────────────────────


class TestRunCoverageGate:
    """Tests for ``coverage_gate.run_coverage_gate()``."""

    @pytest.mark.asyncio
    async def test_disabled_returns_skipped(self) -> None:
        """Gate is skipped when not enabled."""
        result = await coverage_gate.run_coverage_gate(
            "coverage", "/tmp",
        )
        assert result.skipped is True
        assert result.passed is True
        assert "disabled" in result.skip_reason.lower()

    @pytest.mark.asyncio
    async def test_enabled_but_no_tool_skipped(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate is skipped when enabled but coverage package is not installed."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        result = await coverage_gate.run_coverage_gate(
            "coverage", "/tmp",
        )
        assert result.skipped is True
        assert result.passed is True
        assert "neither" in result.skip_reason.lower()

    @pytest.mark.asyncio
    async def test_parse_error_returns_failure(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate fails with permanent failure if coverage report is unparseable."""
        monkeypatch.setenv(ENV_ENABLED, "1")

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=[
                    MagicMock(stdout="", stderr="", returncode=0),
                    MagicMock(stdout="No data", stderr="", returncode=0),
                ],
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "parse" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_coverage_meets_threshold(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate passes when coverage is at or above the threshold."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        monkeypatch.setenv(ENV_THRESHOLD, "70")

        report_with_80 = (
            "TOTAL                   30      6    80%\n"
        )

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=[
                    MagicMock(stdout="", stderr="", returncode=0),
                    MagicMock(stdout=report_with_80, stderr="", returncode=0),
                ],
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is True
        assert "80.0%" in result.output
        assert "70.0%" in result.output

    @pytest.mark.asyncio
    async def test_coverage_below_threshold(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Gate fails when coverage is below the threshold."""
        monkeypatch.setenv(ENV_ENABLED, "1")
        monkeypatch.setenv(ENV_THRESHOLD, "90")

        report_with_50 = (
            "TOTAL                   30     15    50%\n"
        )

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=[
                    MagicMock(stdout="", stderr="", returncode=0),
                    MagicMock(stdout=report_with_50, stderr="", returncode=0),
                ],
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is False
        assert result.failure_class == "permanent"
        assert "below threshold" in result.errors

    @pytest.mark.asyncio
    async def test_timeout_handled(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Timeout during coverage run returns timeout failure."""
        monkeypatch.setenv(ENV_ENABLED, "1")

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=coverage_gate.subprocess.TimeoutExpired(
                    cmd="coverage", timeout=300,
                ),
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is False
        assert result.failure_class == "timeout"
        assert "timed out" in result.errors.lower()

    @pytest.mark.asyncio
    async def test_file_not_found_handled(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """FileNotFoundError during coverage run returns not_found failure."""
        monkeypatch.setenv(ENV_ENABLED, "1")

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=FileNotFoundError(),
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is False
        assert result.failure_class == "not_found"

    @pytest.mark.asyncio
    async def test_unexpected_exception_handled(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Unexpected exceptions return transient failure."""
        monkeypatch.setenv(ENV_ENABLED, "1")

        with (
            patch.object(coverage_gate, "_coverage_available", return_value=True),
            patch.object(
                coverage_gate.subprocess, "run",
                side_effect=PermissionError("Access denied"),
            ),
        ):
            result = await coverage_gate.run_coverage_gate(
                "coverage", "/tmp",
            )

        assert result.passed is False
        assert result.failure_class == "transient"
        assert "unexpected" in result.errors.lower() or "error" in result.errors.lower()


# ── Integration: _run_coverage_gate in phase.py ──────────────────────────────


class TestPhaseRunCoverageGate:
    """Tests for the phase.py ``_run_coverage_gate`` wrapper."""

    @pytest.mark.asyncio
    async def test_wrapper_delegates_to_coverage_gate(self) -> None:
        """_run_coverage_gate delegates to coverage_gate.run_coverage_gate."""
        with patch.object(
            coverage_gate, "run_coverage_gate",
            new=AsyncMock(return_value=GateResult(
                gate="coverage", tool="coverage",
                passed=True, skipped=True,
                skip_reason="disabled",
            )),
        ) as mock_fn:
            result = await _run_coverage_gate("coverage", "/workspace")

        assert result.passed is True
        assert result.skipped is True
        mock_fn.assert_awaited_once_with("coverage", "/workspace")


# ── Gate order integration ──────────────────────────────────────────────────


class TestCoverageGateOrder:
    """Tests that the coverage gate is properly integrated in the tool gate system."""

    def test_coverage_in_default_gate_order(self) -> None:
        """The default gate order includes the coverage gate."""
        gate = ToolGate()
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        assert "coverage" in gate_names

    def test_coverage_position_is_after_tests(self) -> None:
        """Coverage gate comes after tests in the default gate order."""
        gate = ToolGate()
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        # coverage must come after tests so coverage can measure test execution
        tests_idx = gate_names.index("tests")
        coverage_idx = gate_names.index("coverage")
        assert coverage_idx > tests_idx

    def test_coverage_gate_can_be_excepted(self) -> None:
        """The coverage gate can be skipped via add_exception."""
        gate = ToolGate()
        gate.add_exception("Testing", "coverage")
        gates = gate.get_gates_for_phase("Testing")
        gate_names = [g[0] for g in gates]
        assert "coverage" not in gate_names

    def test_coverage_excepted_for_coding(self) -> None:
        """Coverage is excepted during Coding phase."""
        gate = ToolGate()
        gate.add_exception("Coding", "coverage")
        gates = gate.get_gates_for_phase("Coding")
        gate_names = [g[0] for g in gates]
        assert "coverage" not in gate_names
