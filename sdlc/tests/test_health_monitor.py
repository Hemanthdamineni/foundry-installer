"""Tests for HealthMonitor: periodic polling, required/optional, skip/fail-closed."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from sdlc.adapters.base import ToolAdapter, ToolCapability
from sdlc.runtime.health_monitor import AdapterHealth, HealthMonitor, HealthStatus


class _FakeAdapter(ToolAdapter):
    """Minimal concrete adapter for testing."""

    def __init__(self, name: str = "fake", healthy: bool = True) -> None:
        self._name = name
        self._healthy = healthy
        self._healthcheck_calls = 0

    @property
    def name(self) -> str:
        return self._name

    @property
    def capability(self) -> ToolCapability:
        return ToolCapability.LINT

    async def validate(self, task) -> bool:
        return True

    async def execute(self, task) -> dict:
        return {"passed": True}

    async def healthcheck(self) -> bool:
        self._healthcheck_calls += 1
        return self._healthy


class TestHealthMonitorRegistration:
    def test_register_adapter(self) -> None:
        hm = HealthMonitor()
        adapter = _FakeAdapter("ruff")
        hm.register(adapter, required=True)
        health = hm.get_health("ruff")
        assert health is not None
        assert health.name == "ruff"
        assert health.required is True
        assert health.status == HealthStatus.UNKNOWN

    def test_register_optional_adapter(self) -> None:
        hm = HealthMonitor()
        adapter = _FakeAdapter("coverage")
        hm.register(adapter, required=False)
        health = hm.get_health("coverage")
        assert health is not None
        assert health.required is False


class TestHealthMonitorCheckAll:
    @pytest.mark.asyncio
    async def test_check_all_healthy(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("ruff", healthy=True))
        hm.register(_FakeAdapter("mypy", healthy=True))
        results = await hm.check_all()
        assert results["ruff"].status == HealthStatus.HEALTHY
        assert results["mypy"].status == HealthStatus.HEALTHY
        assert results["ruff"].consecutive_failures == 0

    @pytest.mark.asyncio
    async def test_check_all_unhealthy_required(self) -> None:
        hm = HealthMonitor(failure_threshold=1)
        hm.register(_FakeAdapter("ruff", healthy=False), required=True)
        results = await hm.check_all()
        assert results["ruff"].status == HealthStatus.UNHEALTHY
        assert results["ruff"].required is True

    @pytest.mark.asyncio
    async def test_check_all_unhealthy_optional(self) -> None:
        hm = HealthMonitor(failure_threshold=1)
        hm.register(_FakeAdapter("coverage", healthy=False), required=False)
        results = await hm.check_all()
        assert results["coverage"].status == HealthStatus.UNHEALTHY
        assert results["coverage"].required is False

    @pytest.mark.asyncio
    async def test_healthcheck_exception_marks_unhealthy(self) -> None:
        hm = HealthMonitor(failure_threshold=1)

        class _BrokenAdapter(ToolAdapter):
            @property
            def name(self) -> str:
                return "broken"

            @property
            def capability(self) -> ToolCapability:
                return ToolCapability.LINT

            async def validate(self, task) -> bool:
                return True

            async def execute(self, task) -> dict:
                return {"passed": True}

            async def healthcheck(self) -> bool:
                raise RuntimeError("tool not found")

        hm.register(_BrokenAdapter(), required=True)
        results = await hm.check_all()
        assert results["broken"].status == HealthStatus.UNHEALTHY
        assert "tool not found" in results["broken"].last_error


class TestHealthMonitorThreshold:
    @pytest.mark.asyncio
    async def test_needs_threshold_failures_to_mark_unhealthy(self) -> None:
        hm = HealthMonitor(failure_threshold=3)
        adapter = _FakeAdapter("ruff", healthy=False)
        hm.register(adapter, required=True)

        await hm.check_all()
        assert hm.get_health("ruff").status == HealthStatus.UNKNOWN
        assert hm.get_health("ruff").consecutive_failures == 1

        await hm.check_all()
        assert hm.get_health("ruff").status == HealthStatus.UNKNOWN
        assert hm.get_health("ruff").consecutive_failures == 2

        await hm.check_all()
        assert hm.get_health("ruff").status == HealthStatus.UNHEALTHY

    @pytest.mark.asyncio
    async def test_recovery_resets_counter(self) -> None:
        hm = HealthMonitor(failure_threshold=2)
        adapter = _FakeAdapter("ruff", healthy=True)
        hm.register(adapter, required=True)

        adapter._healthy = False
        await hm.check_all()
        await hm.check_all()
        assert hm.get_health("ruff").status == HealthStatus.UNHEALTHY

        adapter._healthy = True
        await hm.check_all()
        assert hm.get_health("ruff").status == HealthStatus.HEALTHY
        assert hm.get_health("ruff").consecutive_failures == 0


class TestHealthMonitorSkipAndFailClosed:
    @pytest.mark.asyncio
    async def test_healthy_adapter_not_skipped(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("ruff", healthy=True), required=True)
        await hm.check_all()
        assert hm.should_skip_gate("ruff") is False
        assert hm.should_fail_closed("ruff") is False

    @pytest.mark.asyncio
    async def test_unhealthy_optional_adapter_skipped(self) -> None:
        hm = HealthMonitor(failure_threshold=1)
        hm.register(_FakeAdapter("coverage", healthy=False), required=False)
        await hm.check_all()
        assert hm.should_skip_gate("coverage") is True
        assert hm.should_fail_closed("coverage") is False

    @pytest.mark.asyncio
    async def test_unhealthy_required_adapter_fail_closed(self) -> None:
        hm = HealthMonitor(failure_threshold=1)
        hm.register(_FakeAdapter("ruff", healthy=False), required=True)
        await hm.check_all()
        assert hm.should_skip_gate("ruff") is False
        assert hm.should_fail_closed("ruff") is True

    @pytest.mark.asyncio
    async def test_unknown_adapter_not_skipped(self) -> None:
        hm = HealthMonitor()
        assert hm.should_skip_gate("nonexistent") is False
        assert hm.should_fail_closed("nonexistent") is False

    @pytest.mark.asyncio
    async def test_healthy_optional_not_skipped(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("coverage", healthy=True), required=False)
        await hm.check_all()
        assert hm.should_skip_gate("coverage") is False


class TestHealthMonitorPolling:
    @pytest.mark.asyncio
    async def test_polling_starts_and_stops(self) -> None:
        hm = HealthMonitor(poll_interval_s=0.1)
        hm.register(_FakeAdapter("ruff", healthy=True))
        await hm.start_polling()
        assert hm._running is True
        await asyncio.sleep(0.25)
        await hm.stop_polling()
        assert hm._running is False
        assert hm.get_health("ruff").status == HealthStatus.HEALTHY

    @pytest.mark.asyncio
    async def test_polling_does_not_start_twice(self) -> None:
        hm = HealthMonitor(poll_interval_s=0.1)
        hm.register(_FakeAdapter("ruff", healthy=True))
        await hm.start_polling()
        await hm.start_polling()
        assert hm._poll_task is not None
        await hm.stop_polling()


class TestHealthMonitorIsHealthy:
    @pytest.mark.asyncio
    async def test_is_healthy_returns_false_for_unknown(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("ruff", healthy=True))
        assert hm.is_healthy("ruff") is False

    @pytest.mark.asyncio
    async def test_is_healthy_returns_true_after_check(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("ruff", healthy=True))
        await hm.check_all()
        assert hm.is_healthy("ruff") is True

    @pytest.mark.asyncio
    async def test_is_healthy_returns_false_for_missing(self) -> None:
        hm = HealthMonitor()
        assert hm.is_healthy("nonexistent") is False


class TestHealthMonitorGetAllHealth:
    @pytest.mark.asyncio
    async def test_get_all_health_returns_copy(self) -> None:
        hm = HealthMonitor()
        hm.register(_FakeAdapter("ruff", healthy=True))
        hm.register(_FakeAdapter("mypy", healthy=True))
        results = hm.get_all_health()
        assert "ruff" in results
        assert "mypy" in results
        assert len(results) == 2


class TestAdapterHealthDataclass:
    def test_defaults(self) -> None:
        h = AdapterHealth(name="test")
        assert h.status == HealthStatus.UNKNOWN
        assert h.consecutive_failures == 0
        assert h.required is True
        assert h.last_error == ""
