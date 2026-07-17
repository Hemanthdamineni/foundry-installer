# FILE: memory/memory-architecture.md

# Memory Architecture

Memory systems are post-MVP.

MVP state authority is SQLite. Latest checkpoints are recovery snapshots.
No vector memory, semantic memory, episodic memory, long-term learning, or
cross-task memory is required for implementation readiness.

Do not wire memory into phase prompts, validation, retry, checkpoint, or recovery
before the deterministic feature loop is complete.

---


# FILE: memory/retrieval-and-context.md

# Retrieval and Context

Advanced retrieval is deferred for MVP.

The MVP runtime validates one feature workflow through `submit_output`,
ToolExecutor, ToolGate, SQLite, checkpoint, and recovery. It does not require
context harvesting, dependency expansion, semantic memory, vector search, or
cross-task learning.

Existing retrieval/indexing files are reference material only until they are
explicitly promoted after the core loop is operational.

---


