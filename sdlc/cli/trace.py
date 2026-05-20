"""Trace viewer CLI — inspect and debug execution traces."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from sdlc.config import Settings
from sdlc.runtime.tracing import Tracer


def _get_tracer() -> Tracer:
    settings = Settings()
    trace_dir = settings.resolve_runtime_path(settings.trace_dir)
    return Tracer(trace_dir=str(trace_dir))


def run_trace(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(
        prog="sdlc-mcp trace",
        description="Inspect and debug SDLC execution traces",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    # sdlc-mcp trace list
    list_p = sub.add_parser("list", help="List all trace IDs")
    list_p.add_argument("--task-id", help="Filter by task ID")
    list_p.add_argument("--json", action="store_true", dest="as_json",
                        help="Output as JSON")

    # sdlc-mcp trace view
    view_p = sub.add_parser("view", help="View spans for a trace ID")
    view_p.add_argument("trace_id", help="Trace ID to view")
    view_p.add_argument("--json", action="store_true", dest="as_json",
                        help="Output as JSON")
    view_p.add_argument("--errors-only", action="store_true",
                        help="Show only error spans")
    view_p.add_argument("--stage", help="Filter by stage name (e.g. schema_validation)")

    # sdlc-mcp trace summary
    summary_p = sub.add_parser("summary", help="Show trace summaries")
    summary_p.add_argument("--json", action="store_true", dest="as_json",
                           help="Output as JSON")

    # sdlc-mcp trace debug
    debug_p = sub.add_parser("debug", help="Debug a stuck task via its traces")
    debug_p.add_argument("task_id", help="Task ID to debug")

    args = parser.parse_args(argv)
    tracer = _get_tracer()

    match args.subcommand:
        case "list":
            return _cmd_list(tracer, args)
        case "view":
            return _cmd_view(tracer, args)
        case "summary":
            return _cmd_summary(tracer, args)
        case "debug":
            return _cmd_debug(tracer, args)
        case _:
            parser.print_help()
            return 1


def _cmd_list(tracer: Tracer, args) -> int:
    trace_ids = tracer.list_trace_ids()
    if args.task_id:
        # Filter by task_id — need to read each trace
        filtered = []
        for tid in trace_ids:
            spans = tracer.read_trace(tid)
            if any(s.get("task_id") == args.task_id for s in spans):
                filtered.append(tid)
        trace_ids = filtered

    if args.as_json:
        print(json.dumps(trace_ids, indent=2))
    else:
        if not trace_ids:
            print("No traces found.")
            return 0
        print(f"Found {len(trace_ids)} trace(s):")
        for tid in trace_ids:
            spans = tracer.read_trace(tid)
            task_id = spans[0].get("task_id", "?") if spans else "?"
            tool = spans[0].get("tool", "?") if spans else "?"
            phase = spans[0].get("phase", "?") if spans else "?"
            errors = sum(1 for s in spans if s.get("level") == "error")
            print(f"  {tid}  task={task_id}  tool={tool}  phase={phase}  errors={errors}")
    return 0


def _cmd_view(tracer: Tracer, args) -> int:
    if not tracer.trace_exists(args.trace_id):
        print(f"Trace not found: {args.trace_id}", file=sys.stderr)
        return 1

    spans = tracer.read_trace(args.trace_id)
    if args.errors_only:
        spans = [s for s in spans if s.get("level") == "error"]
    if args.stage:
        spans = [s for s in spans if args.stage in (s.get("tool") or "")]

    if args.as_json:
        print(json.dumps(spans, indent=2))
    else:
        if not spans:
            print("No spans match the filter.")
            return 0
        print(f"Trace {args.trace_id} — {len(spans)} span(s):")
        print()
        for span in spans:
            level = span.get("level", "info").upper()
            tool = span.get("tool", "?")
            msg = span.get("message", "")
            duration = span.get("duration_ms")
            dur_str = f" {duration}ms" if duration is not None else ""
            error = span.get("error")
            err_str = f" ERROR: {error}" if error else ""
            metadata = span.get("metadata", {})
            meta_str = ""
            if metadata:
                meta_str = " " + json.dumps(metadata)
            print(f"  [{level}] {tool}{dur_str}{err_str}{meta_str}")
            if msg:
                print(f"         {msg}")
    return 0


def _cmd_summary(tracer: Tracer, args) -> int:
    summaries = tracer.get_summaries()
    if args.as_json:
        print(json.dumps(summaries, indent=2))
    else:
        if not summaries:
            print("No trace summaries found.")
            return 0
        print(f"Trace summaries — {len(summaries)} entry/entries:")
        print()
        for s in summaries:
            tid = s.get("trace_id", "?")
            task = s.get("task_id", "?")
            phases = s.get("phases", [])
            duration = s.get("duration_s", 0)
            print(f"  {tid}  task={task}  phases={phases}  duration={duration:.1f}s")
    return 0


def _cmd_debug(tracer: Tracer, args) -> int:
    """Debug a stuck task by finding its traces and showing error spans."""
    trace_ids = tracer.list_trace_ids()
    task_traces = []
    for tid in trace_ids:
        spans = tracer.read_trace(tid)
        if any(s.get("task_id") == args.task_id for s in spans):
            task_traces.append((tid, spans))

    if not task_traces:
        print(f"No traces found for task: {args.task_id}", file=sys.stderr)
        return 1

    print(f"Debug traces for task {args.task_id}:")
    print(f"Found {len(task_traces)} trace(s).")
    print()

    for tid, spans in task_traces:
        errors = [s for s in spans if s.get("level") == "error"]
        stages = [s for s in spans if s.get("tool", "").startswith("stage:")]
        last_stage = stages[-1] if stages else None

        print(f"Trace: {tid}")
        print(f"  Total spans: {len(spans)}")
        print(f"  Error spans: {len(errors)}")
        print(f"  Last stage: {last_stage.get('tool', '?')} — {last_stage.get('message', '?')}"
              if last_stage else "  No stage spans found")

        if errors:
            print("  Errors:")
            for e in errors:
                tool = e.get("tool", "?")
                msg = e.get("message", "")
                err = e.get("error", "")
                print(f"    [{tool}] {msg} — {err}")
        print()

    # Determine if task is stuck
    last_trace = task_traces[-1][1]
    last_span = last_trace[-1] if last_trace else None
    if last_span and last_span.get("level") == "error":
        print("DIAGNOSIS: Last operation failed.")
        print(f"  Failed at: {last_span.get('tool', '?')}")
        print(f"  Error: {last_span.get('error', '?')}")
        print("  Action: Check the error details above and retry or fix the issue.")
    elif last_span and last_span.get("tool") == "sdlc_submit_output":
        print("DIAGNOSIS: Last submit completed (may have succeeded or failed).")
        print("  Action: Call sdlc_get_next_action to check current phase.")
    else:
        print("DIAGNOSIS: Unclear state. Check trace details above.")
    return 0
