"""Tests for P5-03: Judge fail-open/fail-closed policy."""

from __future__ import annotations

import os
from unittest.mock import AsyncMock, patch

import pytest

from sdlc.engine.judge import JudgeVerdict
from sdlc.models import PhaseRecord, PhaseStatus


class TestJudgeFailPolicy:
    """Test SDLC_JUDGE_FAIL_POLICY environment variable behavior."""

    def test_default_policy_is_open(self) -> None:
        """Default policy should be 'open'."""
        from importlib import reload
        import sdlc.runtime.tools.phase as phase_mod
        original = os.environ.get("SDLC_JUDGE_FAIL_POLICY")
        if "SDLC_JUDGE_FAIL_POLICY" in os.environ:
            del os.environ["SDLC_JUDGE_FAIL_POLICY"]
        reload(phase_mod)
        assert phase_mod.JUDGE_FAIL_POLICY == "open"
        if original is not None:
            os.environ["SDLC_JUDGE_FAIL_POLICY"] = original
        else:
            os.environ.pop("SDLC_JUDGE_FAIL_POLICY", None)
        reload(phase_mod)

    def test_closed_policy_from_env(self) -> None:
        """SDLC_JUDGE_FAIL_POLICY=closed should set policy to closed."""
        from importlib import reload
        import sdlc.runtime.tools.phase as phase_mod
        original = os.environ.get("SDLC_JUDGE_FAIL_POLICY")
        os.environ["SDLC_JUDGE_FAIL_POLICY"] = "closed"
        reload(phase_mod)
        assert phase_mod.JUDGE_FAIL_POLICY == "closed"
        if original is not None:
            os.environ["SDLC_JUDGE_FAIL_POLICY"] = original
        else:
            os.environ.pop("SDLC_JUDGE_FAIL_POLICY", None)
        reload(phase_mod)


class TestJudgeVerdictPersistence:
    """Test that judge verdict is persisted in PhaseRecord."""

    def test_phase_record_has_judge_verdict_field(self) -> None:
        """PhaseRecord should have judge_verdict field."""
        record = PhaseRecord(
            phase="Coding",
            status=PhaseStatus.ACCEPTED,
            judge_verdict={"passed": True, "reason": "Good code"},
        )
        assert record.judge_verdict is not None
        assert record.judge_verdict["passed"] is True

    def test_phase_record_judge_verdict_optional(self) -> None:
        """judge_verdict should be optional."""
        record = PhaseRecord(
            phase="Coding",
            status=PhaseStatus.ACCEPTED,
        )
        assert record.judge_verdict is None

    def test_rejected_record_with_verdict(self) -> None:
        """Rejected PhaseRecord should store verdict."""
        verdict = JudgeVerdict(
            passed=False,
            reason="Missing docstrings",
            issues=["docstrings"],
            severity="warning",
        )
        record = PhaseRecord(
            phase="Coding",
            status=PhaseStatus.REJECTED,
            error="Missing docstrings",
            judge_verdict=verdict.model_dump(mode="json"),
        )
        assert record.judge_verdict is not None
        assert record.judge_verdict["passed"] is False
        assert record.judge_verdict["reason"] == "Missing docstrings"
