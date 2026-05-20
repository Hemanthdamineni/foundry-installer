"""sdlc-mcp backup — create an online backup of the SDLC database."""

from __future__ import annotations

import asyncio
import sys

from sdlc.config import Settings
from sdlc.runtime.store_sqlite import SqliteStore


def run_backup() -> int:
    settings = Settings()
    db_path = settings.resolve_runtime_path(settings.db_path)
    store = SqliteStore(db_path)

    async def _backup() -> str:
        await store.initialize()
        try:
            return await store.backup()
        finally:
            await store.close()

    try:
        backup_path = asyncio.run(_backup())
        print(f"Backup created: {backup_path}")
        return 0
    except Exception as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1
