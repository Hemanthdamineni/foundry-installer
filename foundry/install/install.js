#!/usr/bin/env node
/**
 * Foundry postinstall hook (DEPRECATED)
 *
 * This package (@hemanthdamineni/foundry) is a frozen archive.
 * The modernized Foundry runtime lives at:
 *   https://github.com/Hemanthdamineni/foundry
 *
 * Install the modernized runtime instead:
 *   git clone https://github.com/Hemanthdamineni/foundry.git
 *   cd foundry
 *   pixi install
 *   pixi run foundry init    # bootstrap a workspace
 *   pixi run foundry mcp     # start the MCP server
 *
 * See https://github.com/Hemanthdamineni/foundry/blob/main/docs/ARCHITECTURE.md
 * for the runtime architecture and quickstart.
 */

console.error(
  [
    "",
    "  @hemanthdamineni/foundry (npm) is deprecated.",
    "",
    "  The modernized Foundry runtime is at:",
    "    https://github.com/Hemanthdamineni/foundry",
    "",
    "  Install with:",
    "    git clone https://github.com/Hemanthdamineni/foundry.git",
    "    cd foundry",
    "    pixi install",
    "    pixi run foundry init",
    "    pixi run foundry mcp",
    "",
    "  This npm package is a frozen archive and no longer installs.",
    "",
  ].join("\n")
);
process.exit(0);
