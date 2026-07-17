"""Phase tools — get_next_action, submit_output, request_approval."""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

MAX_GATE_RETRY_CEILING = int(os.environ.get("SDLC_MAX_GATE_RETRY_CEILING", "3"))

from sdlc.engine.orchestrator import OrchestratorError
from sdlc.engine.schema_checks import validate_phase_output
from sdlc.models import (
    Checkpoint,
    DebateTranscript,
    DecisionAction,
    JudgeVerdict,
    PhaseRecord,
    PhaseStatus,
    Task,
    TaskStatus,
    WriteOp,
)
from sdlc.runtime import coverage_gate, secret_scanner, security_gate
from sdlc.runtime.tool_executor import ToolResult
from sdlc.runtime.tool_gate import GateResult

if TYPE_CHECKING:
    from sdlc.engine.checkpoint import CheckpointManager
    from sdlc.engine.debate_runtime import DebateRuntime
    from sdlc.engine.execution_policy import ExecutionPolicy
    from sdlc.engine.judge import JudgeEngine
    from sdlc.engine.orchestrator import OrchestratorFSM
    from sdlc.runtime.pipelines.default import IndexPipeline
    from sdlc.runtime.tool_executor import ToolExecutor
    from sdlc.runtime.tool_gate import ToolGate, GateSequenceResult
    from sdlc.runtime.tracing import Tracer
    from sdlc.runtime.write_queue import WriteQueue


def _routes(model_routing: dict[str, Any]) -> dict[str, dict[str, Any]]:
    phases = model_routing.get("phases", {})
    if not isinstance(phases, dict):
        return {}
    return {
        str(phase): route if isinstance(route, dict) else {}
        for phase, route in phases.items()
    }


def _route_for(model_routing: dict[str, Any], phase: str) -> dict[str, Any]:
    route = _routes(model_routing).get(phase, {})
    defaults = model_routing.get("defaults", {})
    if isinstance(defaults, dict):
        return {**defaults, **route}
    return route


async def get_next_action(  # noqa: PLR0913 - tool wiring keeps runtime dependencies explicit.
    store: StoreBackend,
    _checkpoint_mgr: CheckpointManager,
    orchestrator: OrchestratorFSM,
    task_id: str,
    model_routing: dict[str, Any],
    tracer: Tracer | None = None,
    index_pipeline: IndexPipeline | None = None,
) -> dict[str, Any]:
    raw = await store.get_task(task_id)
    if raw is None:
        return {"error": f"Task not found: {task_id}"}
    task = Task(**raw)
    phase = task.current_phase
    graph = orchestrator.graph
    route = _route_for(model_routing, phase)
    history = await store.get_history(task_id)
    if tracer is not None:
        await tracer.record_span(
            tracer.create_trace_id(),
            phase=phase,
            tool="sdlc_get_next_action",
            task_id=task_id,
        )

    relevant_files: list[str] = []
    context_chunks: list[dict[str, Any]] = []
    graph_summary: dict[str, Any] = {}

    if index_pipeline is not None:
        ctx = await index_pipeline.get_context_for_phase(
            phase=phase,
            target_files=None,
            description=task.description,
        )
        relevant_files = ctx.get("relevant_files", [])
        context_chunks = ctx.get("context_chunks", [])
        graph_summary = ctx.get("graph_summary", {})

    return {
        "task_id": task_id,
        "phase": phase,
        "phase_index": graph.index_of(phase),
        "subagent": route.get("subagent", "dev-sdlc"),
        "model": route.get("model", model_routing.get("default_model", "qwen3:8b")),
        "fallback_models": route.get("fallback_models", []),
        "prompt": _phase_prompt(phase, task.description),
        "context": {
            "task_description": task.description,
            "previous_outputs": history or [
                record.model_dump(mode="json") for record in task.history
            ],
            "relevant_files": relevant_files,
            "context_chunks": context_chunks,
            "graph_summary": graph_summary,
        },
        "constraints": {
            "must_produce": _phase_requirements(phase),
            "must_not_do": _phase_restrictions(phase),
            "bash_allowed_patterns": _phase_bash_patterns(phase, route),
        },
        "mode": task.mode,
        "requires_approval": task.requires_approval,
        "progress": graph.progress(phase),
    }


def _phase_prompt(phase: str, description: str) -> str:
    return (
        f"You are executing the {phase} phase for this SDLC task:\n\n"
        f"{description}\n\n"
        f"{_phase_requirements(phase)}"
    )


def _phase_requirements(phase: str) -> str:
    requirements = {
        "Chatting": "Clarify the task description and intent.",
        "ContextHarvesting": "Output must include ## Questions and ## Constraints sections. Ask every important question NOW — after spec approval no human questions are allowed.",
        "Specs": "Output must include ## Requirements, ## Scope, ## Constraints sections.",
        "Planning": "Output must include ## Implementation Plan, ## File Changes, ## Risks.",
        "Coding": "Output must reference specific files modified.",
        "Review": "Output must include ## Issues Found, ## Severity, ## Must Fix sections.",
        "Testing": "Output must include ## Test Results, ## Coverage, ## Failed sections.",
        "Done": "Summarize what was accomplished.",
    }
    return requirements.get(phase, "Complete the current phase.")


def _phase_restrictions(phase: str) -> list[str]:
    if phase in {"Coding", "Testing"}:
        return []
    return ["Do not edit files in this phase.", "Do not run mutating shell commands."]


def _phase_bash_patterns(phase: str, route: dict[str, Any]) -> list[str]:
    configured = route.get("bash_allowed_patterns")
    if isinstance(configured, list):
        return [str(item) for item in configured]
    if phase in {"Coding", "Testing"}:
        return [
            "test",
            "build",
            "lint",
            "format",
            "install",
            "npm *",
            "pip *",
            "pixi *",
            "git *",
            "python *",
        ]
    return []


def _debate_dict(transcript: DebateTranscript | None) -> dict[str, Any] | None:
    if transcript is None or transcript.consensus is None:
        return None
    return {
        "rounds": len(transcript.rounds),
        "consensus_reached": transcript.consensus.reached,
        "consensus_passed": transcript.consensus.passed,
        "reason": transcript.consensus.reason,
    }


def _requires_tool_gate(phase: str) -> bool:
    return phase in ("Coding", "Testing")


def _map_to_gate_result(
    gate_name: str,
    tool_name: str,
    result: ToolResult,
) -> GateResult:
    return GateResult(
        gate=gate_name,
        tool=tool_name,
        passed=result.passed,
        output=result.output,
        errors=result.errors,
        duration_ms=result.duration_ms,
        skipped=False,
        failure_class=result.failure_class,
    )


async def _run_secret_scanner_gate(
    gate_name: str,
    payload: dict[str, object],
    workspace_path: str,
) -> GateResult:
    """Run the built-in secret scanner gate.

    Returns a GateResult with findings if secrets are detected, or a skipped
    result when the scanner is disabled via ``SDLC_SECRET_SCANNER_ENABLED``.
    """
    import os as _os

    if not secret_scanner.is_enabled():
        return GateResult(
            gate=gate_name,
            tool="secret_scanner",
            passed=True,
            skipped=True,
            skip_reason="Secret scanner disabled (set SDLC_SECRET_SCANNER_ENABLED=1 to enable)",
        )

    path_val = payload.get("path", workspace_path)
    path_str = str(path_val) if not isinstance(path_val, str) else path_val

    if _os.path.isfile(path_str):
        findings = secret_scanner.scan_file(path_str)
    elif _os.path.isdir(path_str):
        changed = payload.get("changed_files", None)
        if isinstance(changed, list) and changed:
            full = [_os.path.join(path_str, cf) for cf in changed]
            findings = secret_scanner.scan_files(full)
        else:
            findings = secret_scanner.scan_directory(path_str)
    else:
        findings = []

    if not findings:
        return GateResult(
            gate=gate_name,
            tool="secret_scanner",
            passed=True,
            output="No secrets detected.",
            duration_ms=0.0,
        )

    # Summarise findings
    by_sev: dict[str, int] = {}
    for f in findings:
        sev = f.get("severity", "medium")
        by_sev[sev] = by_sev.get(sev, 0) + 1

    critical = by_sev.get("critical", 0)
    high = by_sev.get("high", 0)
    total = len(findings)

    detail_lines: list[str] = []
    for f in findings[:20]:  # limit detail output
        detail_lines.append(
            f"  {f.get('file', '')}:{f.get('line', 0)} [{f.get('severity', '?')}] "
            f"{f.get('type', 'Unknown')}: {f.get('match', '')}"
        )
    output = (
        f"Found {total} potential secret(s) "
        f"({critical} critical, {high} high)\n" + "\n".join(detail_lines)
    )
    if len(findings) > 20:
        output += f"\n  ... and {len(findings) - 20} more finding(s)"

    return GateResult(
        gate=gate_name,
        tool="secret_scanner",
        passed=False,
        output=output[:2000],
        errors=f"{total} secret(s) detected",
        duration_ms=0.0,
    )


async def _run_coverage_gate(
    gate_name: str,
    workspace_path: str,
) -> GateResult:
    """Run the optional, configurable coverage gate.

    Delegates to :func:`coverage_gate.run_coverage_gate` which handles
    enable/disable checks, tool availability, threshold configuration,
    and the actual coverage measurement.

    Returns a ``GateResult`` — skipped when disabled or unavailable,
    passed when coverage meets the threshold, or failed with a
    ``permanent`` failure class otherwise.
    """
    return await coverage_gate.run_coverage_gate(gate_name, workspace_path)


async def _run_security_gate(
    gate_name: str,
    workspace_path: str,
) -> GateResult:
    """Run the optional, configurable security scanning gate.

    Delegates to :func:`security_gate.run_security_gate` which handles
    enable/disable checks, tool availability, tool selection, severity
    filtering, and the actual semgrep/bandit scan.

    Returns a ``GateResult`` — skipped when disabled or unavailable,
    passed when no issues above the severity threshold are found, or
    failed with a ``permanent`` failure class otherwise.
    """
    return await security_gate.run_security_gate(gate_name, workspace_path)


async def _execute_gates(
    tool_executor: ToolExecutor,
    tool_gate: ToolGate,
    gates: list[tuple[str, str]],
    task_id: str,
    phase: str,
    workspace_path: str,
    *,
    all_files: bool = False,
) -> GateSequenceResult:
    changed_files = tool_executor.detect_changed_files(workspace_path)
    payload: dict[str, object] = {
        "task_id": task_id,
        "phase": phase,
        "path": workspace_path,
        "timeout_s": 30,
        "changed_files": changed_files,
    }

    # When all_files is set, override changed-file targeting and run gates
    # against the full workspace rather than only changed files.
    if not all_files:
        # During Coding/Testing phases with detected changes, run each gate
        # tool on changed/affected files individually rather than the full workspace.
        # For the Testing phase, also include test files that correspond to
        # changed source modules.
        if phase == "Coding" and changed_files:
            return await _execute_gates_on_changed(
                tool_executor, tool_gate, gates, task_id, phase, workspace_path,
                changed_files, payload,
            )

        if phase == "Testing" and changed_files:
            affected = sorted(set(changed_files) | set(_affected_test_files(changed_files, workspace_path)))
            return await _execute_gates_on_changed(
                tool_executor, tool_gate, gates, task_id, phase, workspace_path,
                affected, payload,
            )

    gate_results: list[GateResult] = []
    for gate_name, tool_name in gates:
        if tool_name == "secret_scanner":
            gate_result = await _run_secret_scanner_gate(gate_name, payload, workspace_path)
        elif tool_name == "coverage":
            gate_result = await _run_coverage_gate(gate_name, workspace_path)
        elif tool_name == "semgrep":
            gate_result = await _run_security_gate(gate_name, workspace_path)
        else:
            tool_result = await tool_executor.execute(tool_name, payload)
            gate_result = _map_to_gate_result(gate_name, tool_name, tool_result)
        gate_results.append(gate_result)
        if not gate_result.passed and not gate_result.skipped:
            remaining = gates[len(gate_results):]
            for rem_gate_name, rem_tool_name in remaining:
                gate_results.append(
                    GateResult(
                        gate=rem_gate_name,
                        tool=rem_tool_name,
                        passed=False,
                        skipped=True,
                        skip_reason=f"Previous gate failed: {gate_name}",
                    ),
                )
            break
    return tool_gate.evaluate_sequence(gate_results)


def _is_pytest_exit_code_5(result: ToolResult) -> bool:
    """Check if a pytest result means 'no tests collected' (exit code 5)."""
    return result.returncode == 5 and result.tool == "pytest"


def _affected_test_files(changed_files: list[str], workspace_path: str) -> list[str]:
    """Map changed source files to corresponding test files.

    For each changed .py file, search the workspace for test files
    that follow common naming conventions (e.g., ``tests/test_{stem}.py``).

    Returns a sorted, unique list of relative test file paths.
    """
    root = Path(workspace_path)
    if not root.is_dir():
        return []

    affected: set[str] = set()

    for cf in changed_files:
        if not cf.endswith(".py"):
            continue

        stem = Path(cf).stem  # "executor" from "sdlc/runtime/executor.py"

        # Match any tests dir containing a test_{stem}.py file
        for test_file in root.glob(f"**/tests/test_{stem}.py"):
            affected.add(str(test_file.relative_to(root)))

        # Also match test_{stem}.py directly under the workspace root
        direct = root / f"test_{stem}.py"
        if direct.is_file():
            affected.add(f"test_{stem}.py")

        # If the changed file is itself a test file, include it
        if (
            "/test_" in cf
            or "/tests/" in cf
            or cf.startswith("test_")
            or cf.endswith("_test.py")
        ):
            affected.add(cf)

    return sorted(affected)


async def _execute_gates_on_changed(
    tool_executor: ToolExecutor,
    tool_gate: ToolGate,
    gates: list[tuple[str, str]],
    task_id: str,
    phase: str,
    workspace_path: str,
    changed_files: list[str],
    base_payload: dict[str, object],
) -> GateSequenceResult:
    """Run gates per-file on changed files during Coding phase with fail-fast."""
    gate_results: list[GateResult] = []
    root = Path(workspace_path)
    for gate_name, tool_name in gates:
        # Coverage and secret scanner run on the full workspace (not per-file)
        if tool_name == "secret_scanner":
            gate_result = await _run_secret_scanner_gate(gate_name, base_payload, workspace_path)
            gate_results.append(gate_result)
            if not gate_result.passed and not gate_result.skipped:
                remaining = gates[len(gate_results):]
                for rem_gate_name, rem_tool_name in remaining:
                    gate_results.append(
                        GateResult(
                            gate=rem_gate_name,
                            tool=rem_tool_name,
                            passed=False,
                            skipped=True,
                            skip_reason=f"Previous gate failed: {gate_name}",
                        ),
                    )
                break
            continue

        if tool_name == "coverage":
            gate_result = await _run_coverage_gate(gate_name, workspace_path)
            gate_results.append(gate_result)
            if not gate_result.passed and not gate_result.skipped:
                remaining = gates[len(gate_results):]
                for rem_gate_name, rem_tool_name in remaining:
                    gate_results.append(
                        GateResult(
                            gate=rem_gate_name,
                            tool=rem_tool_name,
                            passed=False,
                            skipped=True,
                            skip_reason=f"Previous gate failed: {gate_name}",
                        ),
                    )
                break
            continue

        if tool_name == "semgrep":
            gate_result = await _run_security_gate(gate_name, workspace_path)
            gate_results.append(gate_result)
            if not gate_result.passed and not gate_result.skipped:
                remaining = gates[len(gate_results):]
                for rem_gate_name, rem_tool_name in remaining:
                    gate_results.append(
                        GateResult(
                            gate=rem_gate_name,
                            tool=rem_tool_name,
                            passed=False,
                            skipped=True,
                            skip_reason=f"Previous gate failed: {gate_name}",
                        ),
                    )
                break
            continue

        # Determine which changed files are relevant for this tool
        targets = _gate_targets(tool_name, changed_files)
        if not targets:
            # No relevant files changed — gate passes trivially
            gate_results.append(
                GateResult(
                    gate=gate_name,
                    tool=tool_name,
                    passed=True,
                    output="No relevant changed files to check.",
                ),
            )
            continue

        failed = False
        for cf in targets:
            file_payload = dict(base_payload)
            file_payload["path"] = str(root / cf)
            tool_result = await tool_executor.execute(tool_name, file_payload)

            # Skip "no tests collected" from pytest on non-test files
            if not tool_result.passed and _is_pytest_exit_code_5(tool_result):
                continue

            if not tool_result.passed:
                gate_result = _map_to_gate_result(gate_name, tool_name, tool_result)
                gate_results.append(gate_result)
                failed = True
                break

        if failed:
            remaining = gates[len(gate_results):]
            for rem_gate_name, rem_tool_name in remaining:
                gate_results.append(
                    GateResult(
                        gate=rem_gate_name,
                        tool=rem_tool_name,
                        passed=False,
                        skipped=True,
                        skip_reason=f"Previous gate failed: {gate_name}",
                    ),
                )
            break
        else:
            # All relevant files passed this gate
            gate_results.append(
                GateResult(
                    gate=gate_name,
                    tool=tool_name,
                    passed=True,
                    output=f"All {len(targets)} changed file(s) passed {tool_name}",
                ),
            )

    return tool_gate.evaluate_sequence(gate_results)


def _gate_targets(tool_name: str, changed_files: list[str]) -> list[str]:
    """Filter changed files to those relevant for a given tool.

    For pytest, only include files that look like test files.
    For ruff and mypy, include all Python files.
    For secret_scanner, include all files (secrets can be in any file).
    """
    if tool_name == "pytest":
        return [
            f for f in changed_files
            if f.endswith(".py")
            and ("/test_" in f or "/tests/" in f or f.startswith("test_") or f.endswith("_test.py"))
        ]
    if tool_name == "secret_scanner":
        return list(changed_files)
    # ruff, mypy, and other file-level tools — include all Python files
    return [f for f in changed_files if f.endswith(".py")]


def _is_iteration_limit_reached(
    phase: str,
    resolved: str,
    iteration_count: int,
    max_iterations: int,
) -> bool:
    return phase == "Review" and resolved == "Coding" and iteration_count >= max_iterations


async def _run_debate_if_needed(
    task: Task,
    phase: str,
    output: str,
    verdict: JudgeVerdict,
    debate_runtime: DebateRuntime | None,
) -> tuple[JudgeVerdict, DebateTranscript | None]:
    if debate_runtime is None:
        return verdict, None
    if task.budget.max_debate_rounds <= 0:
        return verdict, None
    if verdict.passed:
        return verdict, None

    transcript = await debate_runtime.run_debate(
        task=task,
        phase=phase,
        output=output,
        budget=task.budget,
    )

    if transcript.consensus and transcript.consensus.reached and transcript.consensus.passed:
        overridden = JudgeVerdict(
            passed=True,
            reason=f"Debate overturns judge: {transcript.consensus.reason}",
            issues=transcript.consensus.disagreement_areas,
            severity="info",
        )
        return overridden, transcript

    return verdict, transcript


async def submit_output(  # noqa: C901, PLR0912, PLR0913
    store: StoreBackend,
    _checkpoint_mgr: CheckpointManager,
    orchestrator: OrchestratorFSM,
    policy: ExecutionPolicy,
    write_queue: WriteQueue,
    task_id: str,
    phase: str,
    output: str,
    max_iterations: int = 8,
    next_phase: str | None = None,
    judge_engine: JudgeEngine | None = None,
    tracer: Tracer | None = None,
    debate_runtime: DebateRuntime | None = None,
    tool_executor: ToolExecutor | None = None,
    tool_gate: ToolGate | None = None,
    workspace_path: str = ".",
    all_files: bool = False,
) -> dict[str, Any]:
    trace_id: str | None = None
    if tracer is not None:
        trace_id = tracer.create_trace_id()

    raw = await store.get_task(task_id)
    if raw is None:
        return {"accepted": False, "error": f"Task not found: {task_id}"}
    task = Task(**raw)

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:load_task",
            task_id=task_id,
            message="Task loaded",
        )

    if task.status in (TaskStatus.DONE, TaskStatus.CANCELLED, TaskStatus.STALLED):
        return {
            "accepted": False,
            "error": f"Task is {task.status.value}. Cannot submit output.",
        }

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="sdlc_submit_output",
            task_id=task_id,
        )

    if task.current_phase != phase:
        return {
            "accepted": False,
            "error": f"Phase mismatch: expected '{task.current_phase}', got '{phase}'",
            "hint": "Call sdlc_get_next_action to resync",
        }

    if phase == "Chatting" and next_phase == "Done" and task.mode != "bugfix":
        return {
            "accepted": False,
            "error": "Chatting -> Done shortcut is disabled for normal feature tasks.",
            "hint": "Omit next_phase or set next_phase to 'Specs'.",
        }

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:guard_checks",
            task_id=task_id,
            message="Guard checks passed",
        )

    budget_check = await policy.check_budget(task)
    if budget_check.action == DecisionAction.ABORT:
        return {
            "accepted": False,
            "error": budget_check.reason,
            "hint": "Budget exhausted. Task will be cancelled.",
        }

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:budget_check",
            task_id=task_id,
            message="Budget check passed",
        )

    try:
        resolved = orchestrator.submit(phase, target=next_phase)
    except OrchestratorError as e:
        return {"accepted": False, "error": str(e), "hint": "Check phase graph configuration."}

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:fsm_resolve",
            task_id=task_id,
            message="FSM resolved",
        )

    schema_violations = validate_phase_output(phase, output)
    if schema_violations:
        record = PhaseRecord(
            phase=phase,
            status=PhaseStatus.REJECTED,
            output=output,
            error="schema_validation_failed",
            completed_at=datetime.now(UTC),
            iteration_count=task.iteration_count,
        )
        task.history.append(record)
        task.updated_at = datetime.now(UTC)
        await write_queue.enqueue(
            WriteOp(target="task", action="update", payload=task.model_dump(mode="json")),
        )
        await write_queue.flush()
        return {
            "accepted": False,
            "error": "Schema validation failed",
            "violations": [
                {
                    "section": v.section,
                    "message": str(v),
                    "details": v.details,
                }
                for v in schema_violations
            ],
        }

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:schema_validation",
            task_id=task_id,
            message="Schema validation passed",
        )

    task.iteration_count += 1

    verdict: JudgeVerdict | None = None
    debate_transcript: DebateTranscript | None = None
    if judge_engine is not None and phase != "Chatting":
        verdict = await judge_engine.evaluate(task, phase, resolved, output)
        if verdict is not None and not verdict.passed:
            verdict, debate_transcript = await _run_debate_if_needed(
                task, phase, output, verdict, debate_runtime,
            )

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:judge_evaluation",
            task_id=task_id,
            message="Judge evaluation done",
        )

    if verdict is not None and not verdict.passed:
        if _is_iteration_limit_reached(phase, resolved, task.iteration_count, max_iterations):
            verdict = JudgeVerdict(
                passed=True,
                reason=f"Max iterations ({max_iterations}) reached, forcing transition",
                issues=verdict.issues,
                severity="warning",
            )
        else:
            record = PhaseRecord(
                phase=phase,
                status=PhaseStatus.REJECTED,
                output=output,
                error=verdict.reason,
                completed_at=datetime.now(UTC),
                iteration_count=task.iteration_count,
            )
            task.history.append(record)
            task.updated_at = datetime.now(UTC)
            await write_queue.enqueue(
                WriteOp(
                    target="task",
                    action="update",
                    payload=task.model_dump(mode="json"),
                ),
            )
            await write_queue.flush()
            result: dict[str, Any] = {
                "accepted": False,
                "error": f"Judge rejected: {verdict.reason}",
                "issues": verdict.issues,
                "severity": verdict.severity,
                "hint": "Fix the issues and resubmit.",
            }
            debate_info = _debate_dict(debate_transcript)
            if debate_info:
                result["debate"] = debate_info
            return result

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:judge_verdict",
            task_id=task_id,
            message="Judge verdict processed",
        )

    if _is_iteration_limit_reached(phase, resolved, task.iteration_count, max_iterations):
        resolved = "Done"

    gate_sequence_result: GateSequenceResult | None = None
    if _requires_tool_gate(phase) and tool_executor is not None and tool_gate is not None:
        gates = tool_gate.get_gates_for_phase(phase)
        if gates:
            _gate_retry_attempt = 0
            while True:
                if task.retry_count >= MAX_GATE_RETRY_CEILING:
                    task.status = TaskStatus.STALLED
                    task.last_failure_reason = "Transient retry ceiling exhausted"
                    task.last_failure_type = "retry_exhausted"
                    task.updated_at = datetime.now(UTC)
                    await write_queue.enqueue(
                        WriteOp(
                            target="task", action="update",
                            payload=task.model_dump(mode="json"),
                        ),
                    )
                    await write_queue.flush()
                    return {
                        "accepted": False,
                        "error": "Transient retry ceiling exhausted. Task stalled.",
                        "task_stalled": True,
                        "retry_count": task.retry_count,
                    }

                gate_sequence_result = await _execute_gates(
                    tool_executor, tool_gate, gates, task_id, phase, workspace_path,
                    all_files=all_files,
                )
                if gate_sequence_result.passed:
                    break

                failed_gate = next(
                    (g for g in gate_sequence_result.gates if not g.passed and not g.skipped),
                    None,
                )
                is_transient = failed_gate is not None and failed_gate.failure_class in (
                    "transient",
                    "timeout",
                )
                if is_transient:
                    task.retry_count += 1
                    task.last_failure_reason = (
                        f"Tool gate failed at '{gate_sequence_result.failed_at}'"
                    )
                    task.last_failure_type = (
                        failed_gate.failure_class if failed_gate else "gate_failed"
                    )
                    task.updated_at = datetime.now(UTC)
                    await write_queue.enqueue(
                        WriteOp(
                            target="task", action="update",
                            payload=task.model_dump(mode="json"),
                        ),
                    )
                    await write_queue.flush()
                    _gate_retry_attempt += 1
                    if _gate_retry_attempt < MAX_GATE_RETRY_CEILING:
                        await asyncio.sleep(min(2.0 ** _gate_retry_attempt, 30.0))
                    continue

                record = PhaseRecord(
                    phase=phase,
                    status=PhaseStatus.REJECTED,
                    output=output,
                    error=f"Tool gate failed at '{gate_sequence_result.failed_at}'",
                    completed_at=datetime.now(UTC),
                    iteration_count=task.iteration_count,
                )
                task.history.append(record)
                task.updated_at = datetime.now(UTC)
                await write_queue.enqueue(
                    WriteOp(
                        target="task",
                        action="update",
                        payload=task.model_dump(mode="json"),
                    ),
                )
                await write_queue.flush()
                return {
                    "accepted": False,
                    "error": f"Tool gate failed at '{gate_sequence_result.failed_at}'",
                    "gate_summary": gate_sequence_result.summary,
                    "gates": [g.model_dump() for g in gate_sequence_result.gates],
                }

    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:tool_gate",
            task_id=task_id,
            message="Tool gate passed",
        )

    record = PhaseRecord(
        phase=phase,
        status=PhaseStatus.ACCEPTED,
        output=output,
        completed_at=datetime.now(UTC),
        iteration_count=task.iteration_count,
    )
    task.history.append(record)
    task.current_phase = resolved
    task.requires_approval = False
    task.retry_count = 0
    task.last_failure_reason = None
    task.last_failure_type = None
    task.updated_at = datetime.now(UTC)
    if resolved == "Done":
        task.status = TaskStatus.DONE
        await store.backup()

    checkpoint = Checkpoint(
        task_id=task_id,
        phase=task.current_phase,
        history=task.history,
        iteration_count=task.iteration_count,
        created_at=datetime.now(UTC),
    )
    await write_queue.enqueue(
        WriteOp(target="task", action="update", payload=task.model_dump(mode="json")),
    )
    await write_queue.enqueue(
        WriteOp(
            target="phase_output",
            action="create",
            payload={
                "task_id": task_id,
                "phase": phase,
                "output": output,
                "status": "accepted",
                "iteration_count": task.iteration_count,
                "judge_verdict": verdict.model_dump(mode="json") if verdict else None,
            },
        ),
    )
    await write_queue.enqueue(
        WriteOp(target="checkpoint", action="create", payload=checkpoint.model_dump(mode="json")),
    )
    await write_queue.flush()

    result = {
        "accepted": True,
        "next_phase": resolved,
        "reason": f"Transition from '{phase}' to '{resolved}'",
        "iteration_count": task.iteration_count,
        "judge_verdict": verdict.model_dump(mode="json") if verdict else None,
    }
    if gate_sequence_result is not None:
        result["gate_summary"] = gate_sequence_result.summary
        result["gates"] = [g.model_dump() for g in gate_sequence_result.gates]
    debate_info = _debate_dict(debate_transcript)
    if debate_info:
        result["debate"] = debate_info
    if trace_id is not None:
        await tracer.record_span(
            trace_id,
            phase=phase,
            tool="stage:phase_mutation",
            task_id=task_id,
            message="Phase mutation done",
        )
    return result


async def request_approval(  # noqa: PLR0913
    store: StoreBackend,
    write_queue: WriteQueue,
    task_id: str,
    phase: str,
    summary: str,
    *,
    approved: bool = False,
    tracer: Tracer | None = None,
) -> dict[str, Any]:
    raw = await store.get_task(task_id)
    if raw is None:
        return {"approved": False, "error": "Task not found"}
    task = Task(**raw)
    if tracer is not None:
        await tracer.record_span(
            tracer.create_trace_id(),
            phase=phase,
            tool="sdlc_request_approval",
            task_id=task_id,
        )
    task.requires_approval = not approved
    task.updated_at = datetime.now(UTC)
    await write_queue.enqueue(
        WriteOp(target="task", action="update", payload=task.model_dump(mode="json")),
    )
    await write_queue.flush()
    if approved:
        return {"approved": True, "feedback": "Approved.", "phase": phase, "summary": summary}
    return {
        "approved": False,
        "pending": True,
        "phase": phase,
        "feedback": "Approval pending. Re-run sdlc_request_approval with approved=true.",
        "summary": summary,
    }
