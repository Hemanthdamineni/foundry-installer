# FILE: workflows/workflow-internals.md

# Workflow Internals

MVP workflow internals are intentionally limited to the `feature` graph.

## Supported Workflow

```text
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
```

`Review -> Coding` is the only MVP back edge.

The existing `Chatting -> Done` edge must not act as an accidental shortcut for
normal feature tasks. It is disabled or explicitly governed by an
early-completion policy with persisted reason and tests.

## Deferred Workflow Templates

Bugfix, docs, refactor, research, and feature-harvesting graph files may exist,
but are not operational workflow support until mode-to-graph selection,
validation, persistence, recovery, and integration tests exist for each.

## Implementation Rule

Graph file existence is not workflow readiness. A workflow is operational only
when a task can run through `submit_output`, persist accepted/rejected history,
enforce validation, checkpoint, and recover.

---


# FILE: workflows/workflow-reference.md

# Workflow Reference

> MVP workflow reference. Feature is the only supported workflow before MVP
> completion.

## Supported MVP Workflow

### Feature

```
Chatting -> Specs -> Planning -> Coding -> Review -> Testing -> Done
                         ^                 |
                         +-- Review -> Coding
```

The host agent drives each phase using:

1. `sdlc_create_task(description, mode="feature")`
2. `sdlc_get_next_action(task_id)`
3. `sdlc_submit_output(task_id, phase, output, next_phase?)`
4. repeat until Done

## Unsupported Before MVP

These graph files may exist but are not operational workflow support:

- bugfix;
- refactor;
- research;
- docs;
- feature harvesting;
- review-only.

Until mode-specific graph selection is implemented, non-feature modes must be
rejected or clearly reported as unsupported. They must not silently run the
feature graph.

## Feature Acceptance

Feature workflow is operational only when:

- every transition goes through `submit_output`;
- schema-invalid outputs are rejected;
- Coding and Testing require ToolGate approval;
- rejected attempts remain visible;
- accepted transitions write SQLite state and latest checkpoint;
- restart/resume returns the latest accepted phase.

---


