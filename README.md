# Foundry Installer (Archived)

> **This repository is frozen.** The installer's source code is preserved
> here as a historical archive of the pre-consolidation npm package
> `@hemanthdamineni/foundry`, last updated **2026-07-17**.

> **Use the modernized runtime instead:**
> [Hemanthdamineni/foundry](https://github.com/Hemanthdamineni/foundry)
> is the single canonical foundry project. It supersedes this installer
> with the modernized Python runtime (504 tests, 6 split `sdlc-*`
> packages, 8 features, 12 CLI commands, MCP server, OpenCode
> integration). The npm package `@hemanthdamineni/foundry` now resolves
> to that runtime.

## What this archive contains

This repository was the original Foundry SDLC runtime, frozen at
commit `6e54ec5` (2026-07-17). It contains:

- `sdlc/` — the original monolithic Python SDLC runtime (the predecessor
  to `src/foundry/features/sdlc_runtime/`)
- `sdlc-mcp/src/sdlc_mcp/` — the original FastMCP server (predecessor to
  `src/foundry/features/mcp/server.py`)
- `.opencode/` — the original OpenCode integration layer (skills,
  prompts, context, plugins) — the modernized equivalent lives in
  the canonical repo
- `ARCHITECTURE.md`, `ROADMAP.md`, `TODO.md`, `plan.md` — the original
  planning documents. The canonical repo's `docs/` has the curated
  historical versions
- 21 commits of development history

## Why it's archived

The modernized runtime in [Hemanthdamineni/foundry](https://github.com/Hemanthdamineni/foundry)
absorbs all of the installer's functionality. The split into
`src/foundry/` (CLI, core, features, tui) and `packages/sdlc-*`
(6 split packages) replaced the monolithic `sdlc/` and `sdlc-mcp/`
trees here. Maintaining two parallel implementations was not
sustainable; the modernized runtime is the single source of truth.

## For historical reference

The original design plan is preserved in the canonical repo at
[`docs/design/plan-original.md`](https://github.com/Hemanthdamineni/foundry/blob/main/docs/design/plan-original.md),
with a table mapping each original concept to its modernized location.
The original MVP execution logs are at
[`docs/history/`](https://github.com/Hemanthdamineni/foundry/tree/main/docs/history).

## Archived layout

```
foundry-installer/                  (this repo, frozen)
├── sdlc/                           original Python SDLC runtime
├── sdlc-mcp/src/sdlc_mcp/          original FastMCP server
├── foundry/                        install-time subdir (npm packaging, original opencode)
├── .opencode/                      original OpenCode integration
├── .agents/                        original agent definitions
├── config/                         original configs
├── ARCHITECTURE.md, ROADMAP.md,    planning docs
│   TODO.md, plan.md
└── (21 commits, last: 2026-07-17)
```

## License

Same terms as the canonical foundry repo.
