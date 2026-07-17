# FILE: observability/metrics-and-telemetry.md

# Metrics and Telemetry

Observability is post-core-MVP except for minimal diagnostics required to debug
the authoritative submit path.

## MVP Requirement

The runtime should expose or log enough information to diagnose:

- submit stage reached;
- accept/reject decision;
- ToolExecutor command result;
- ToolGate result;
- checkpoint write result;
- retry count and last failure reason;
- recovery/resume outcome.

## Deferred

Dashboards, Prometheus export, analytics, benchmark reporting, confidence
analytics, and advanced telemetry aggregation are deferred. They must not block
the deterministic feature loop.

## Status Rule

Existing logging modules may be useful, but they are not production observability
until the submit path emits stage-level events and failure-path tests assert the
important records.

---


# FILE: observability/tracing-and-debugging.md

# Tracing and Debugging

Tracing for MVP is a debugging aid, not a runtime authority.

## MVP Trace Points

Useful stage-level trace points:

1. task loaded;
2. phase checked;
3. FSM target resolved;
4. schema validation result;
5. optional judge result;
6. ToolExecutor result;
7. ToolGate result;
8. persistence/checkpoint result;
9. recovery/resume result.

## Non-Goals

MVP tracing does not provide distributed tracing, deterministic replay, prompt
rollback, dashboard timelines, or cross-run analytics.

## Debugging Rule

If trace data disagrees with SQLite task state, SQLite wins for MVP. Trace data
can explain decisions; it cannot advance or recover tasks.

---


